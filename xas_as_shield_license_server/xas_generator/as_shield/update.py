"""Consulta por SFTP y aplica entregas de Odoo mediante un procedimiento local."""

# El actualizador consulta el índice por SFTP, verifica la entrega y delega
# la instalación al coordinador local cuando corresponde.
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import zipfile

from .releases import INTEGRITY_FILE, RUNTIME, VERSION, inspect_zip, verify_manifest, verify_module_files


def fetch(config, name, target):
    """Transfiere un archivo remoto a la ruta local `target` con OpenSSH.

    El llamador indica `name` (el índice o el ZIP) y verifica su contenido
    después de la transferencia. Esta función solo establece la conexión
    SFTP y guarda los bytes descargados.
    """
    # La ruta remota se arma con el directorio publicado, el código del
    # proyecto y el nombre del archivo. Restringe el directorio a una ruta
    # absoluta con caracteres válidos y sin segmentos de retroceso.
    remote = config['remote_root']
    if not re.fullmatch(r'/[a-zA-Z0-9._/-]+', remote) or '..' in Path(remote).parts:
        raise ValueError('Ruta SFTP inválida.')
    # OpenSSH recibe un destino en formato usuario@servidor. El puerto
    # se pasa por separado con -P cuando está configurado.
    endpoint = config['sftp']
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+@[a-zA-Z0-9_.-]+', endpoint):
        raise ValueError('Identifica el destino SFTP como usuario@servidor.')
    # Esto es una instrucción del intérprete de SFTP, no un comando del
    # shell. get recibe primero la ruta remota y luego el destino local.
    # Las comillas permiten que el destino local tenga espacios, como
    # sucede en Library/Application Support en macOS.
    batch = f'get {remote.rstrip("/")}/{config["project"]}/{name} "{target}"\n'
    # BatchMode evita que un cron quede esperando credenciales. La
    # comprobación estricta exige reconocer la clave de host del servidor.
    options = ['-oBatchMode=yes', '-oStrictHostKeyChecking=yes']
    # La identidad privada se usa para autenticar al cliente. -i indica
    # el archivo y IdentitiesOnly limita las identidades ofrecidas.
    if config.get('identity_file'):
        options.extend(['-oIdentitiesOnly=yes', '-i', config['identity_file']])
    # known_hosts autentica al servidor. Si hay un archivo dedicado para
    # AS Shield, usa ese archivo y descarta el almacén global de OpenSSH.
    if config.get('known_hosts'):
        known_hosts = config['known_hosts']
        if any(character in known_hosts for character in ('"', '\n', '\r')):
            raise ValueError('Ruta de known_hosts inválida.')
        # OpenSSH analiza el valor de -o como configuración, incluso si
        # subprocess lo pasa como un solo argumento. Conserva las comillas.
        options.extend([f'-oUserKnownHostsFile="{known_hosts}"',
                        '-oGlobalKnownHostsFile=/dev/null'])
    if 'sftp_port' in config:
        port = config['sftp_port']
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Puerto SFTP inválido.')
        options.extend(['-P', str(port)])
    # Ejecuta el binario sftp sin abrir un shell. -b - lee el lote desde
    # la entrada estándar, donde input entrega el get. Si sftp devuelve un
    # error o supera cinco minutos, subprocess lo comunica al trabajador.
    subprocess.run(
        ['sftp', *options, '-b', '-', endpoint],
        input=batch, text=True, check=True, timeout=300,
    )


def digest(path, md5=None):
    """Calcula la huella del ZIP sin cargarlo completo en memoria."""
    sha256 = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            sha256.update(chunk)
            if md5 is not None:
                md5.update(chunk)
    return sha256.hexdigest()


def verify_package(path, release):
    """Compara ambas huellas en una sola lectura, usando el índice autenticado."""
    if path.stat().st_size != release['size']:
        raise ValueError('El tamaño del ZIP no coincide con la entrega firmada.')
    md5 = hashlib.md5(usedforsecurity=False) if 'md5' in release else None
    if digest(path, md5) != release['sha256']:
        raise ValueError('El ZIP fue modificado o no corresponde a la entrega firmada (SHA-256).')
    if md5 is not None and md5.hexdigest() != release['md5']:
        raise ValueError('La huella MD5 del ZIP no coincide con el índice firmado.')


def verify_local_package(config, package, index):
    """Verifica un ZIP tal como fue entregado antes de extraerlo para Odoo."""
    if index.stat().st_size > 65536:
        raise ValueError('El índice supera el tamaño permitido.')
    release = verify_manifest(index.read_bytes(), config['project'], config['public_key'])
    verify_package(package, release)
    with zipfile.ZipFile(package) as archive:
        if inspect_zip(archive, config['project']) != release['modules']:
            raise ValueError('Los módulos del ZIP no coinciden con el índice firmado.')
    return release


def apply_delivery(config, state_dir, apply, download=fetch, version=None, archive_output=None, keep_download=False):
    """Verifica la última entrega, prepara los módulos y delega la instalación al servidor local."""
    project = config['project']
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', project):
        raise ValueError('Código de proyecto inválido.')
    if version is not None and (apply or not VERSION.fullmatch(version)):
        raise ValueError('Una versión histórica solo se puede verificar en este flujo.')
    if apply and archive_output is not None:
        raise ValueError('La exportación del ZIP es una operación de verificación.')
    if keep_download and (apply or version or archive_output is not None):
        raise ValueError('La descarga programada solo admite la entrega vigente.')
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state_dir / 'update.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _update_locked(config, state_dir, apply, download, version, archive_output, keep_download)


def _update_locked(config, state_dir, apply, download, version, archive_output, keep_download):
    """Procesa una entrega mientras el llamador mantiene el bloqueo del proyecto.

    `download` recibe la configuración, el nombre remoto y la ruta local.
    `version` permite verificar una entrega histórica. `archive_output` exporta
    una copia y `keep_download` conserva el ZIP vigente para instalarlo después.
    Devuelve un par con el resultado y los datos del índice firmado.
    """
    # Lee la última entrega que se completó en este modo. Un ZIP descargado
    # se registra por separado de una instalación confirmada.
    state_file = state_dir / ('downloaded.json' if keep_download else 'installed.json')
    previous = json.loads(state_file.read_text()) if state_file.exists() else {}
    # El índice, el ZIP y la extracción se preparan fuera de addons_path.
    # Al salir del bloque, Python limpia esta carpeta incluso si hay un error.
    with tempfile.TemporaryDirectory(prefix='xas-update-', dir=state_dir) as temporary:
        stage = Path(temporary)
        index = stage / 'latest.json'
        download(config, f'{version}.json' if version else 'latest.json', index)
        # Limita el tamaño antes de leer y verificar el índice recibido.
        if index.stat().st_size > 65536:
            raise ValueError('El índice supera el tamaño permitido.')
        # La firma limita qué ZIP puede pedir el cliente y qué huella debe coincidir.
        release = verify_manifest(index.read_bytes(), config['project'], config['public_key'])
        if version and release['version'] != version:
            raise ValueError('El índice firmado pertenece a otra versión.')
        # Evita descargar dos veces la misma entrega. Si se esperaba conservar
        # el ZIP y desapareció, vuelve a descargarlo aunque la versión coincida.
        if not version and archive_output is None and previous.get('version') == release['version']:
            if previous['sha256'] != release['sha256']:
                raise ValueError('La versión instalada cambió de huella.')
            if not keep_download or (state_dir / release['file']).is_file():
                return 'al día', release
        # El flujo vigente rechaza volver a una entrega anterior a la registrada.
        if not version and previous and release['version'] < previous['version']:
            raise ValueError('El índice apunta a una versión anterior. Solicita una recuperación en QA.')
        # El nombre, el tamaño y la huella esperados ya están autenticados
        # por el índice. Valida el ZIP completo antes de abrirlo.
        package = stage / release['file']
        download(config, release['file'], package)
        verify_package(package, release)
        files = stage / 'addons'
        with zipfile.ZipFile(package) as archive:
            # Revisa las entradas y la pertenencia al proyecto antes de extraer.
            # La entrega vigente debe conservar todos los módulos registrados.
            modules = inspect_zip(archive, config['project'])
            if modules != release['modules']:
                raise ValueError('Los módulos del ZIP no coinciden con el índice firmado.')
            if not version and set(previous.get('modules', config.get('installed_modules', []))) - set(modules):
                raise ValueError('La entrega omite módulos existentes. Publica un paquete completo.')
            if apply:
                archive.extractall(files)
                # Las entregas nuevas verifican también el código extraído.
                # Los ZIP anteriores conservan la comprobación del índice.
                policy = json.loads((files / RUNTIME / 'xas_catalog.json').read_text())[config['project']]
                for module in [RUNTIME, *modules]:
                    folder = files / module
                    if policy.get('xas_integrity_required') or (folder / INTEGRITY_FILE).exists():
                        verify_module_files(folder, config['project'], module, config['public_key'])
        # Si solo se pidió verificar, termina sin tocar el servicio. Conserva
        # el ZIP cuando se solicitó o cópialo al destino explícito de exportación.
        if not apply:
            if keep_download:
                package.replace(state_dir / release['file'])
                marker = stage / 'downloaded.json'
                marker.write_text(json.dumps(release))
                # Publica el marcador después de guardar el ZIP completo.
                marker.replace(state_file)
                return 'descargada', release
            if archive_output is not None:
                with package.open('rb') as source, archive_output.open('xb') as target:
                    shutil.copyfileobj(source, target)
            return 'verificada', release
        # El coordinador configurado localmente instala y comprueba Odoo.
        # Recibe solo rutas como argumentos de subprocess. El ZIP y el índice
        # no eligen el ejecutable ni se interpretan mediante un shell.
        pending = state_dir / 'pending.json'
        if pending.exists():
            raise ValueError('Hay una aplicación previa sin confirmar. Revisa Odoo antes de reintentar.')
        command = shlex.split(config['apply_command'])
        if not command or not Path(command[0]).is_absolute():
            raise ValueError('Indica la ruta absoluta del comando local de actualización.')
        # Registra la entrega pendiente antes de detener Odoo. Solo una ejecución
        # exitosa puede convertir ese registro en la versión instalada.
        pending.write_text(json.dumps(release))
        subprocess.run([*command, str(files), str(index)], check=True, timeout=3600)
        # Si el coordinador falla o agota el tiempo, queda pending.json para
        # revisión. Solo la salida exitosa actualiza installed.json.
        pending.replace(state_file)
        return 'aplicada', release


def main():
    """Verifica o aplica la última entrega firmada desde una configuración local."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config', type=Path)
    parser.add_argument('--aplicar', action='store_true')
    parser.add_argument('--version', help='Verifica una versión histórica sin aplicarla.')
    parser.add_argument('--guardar-zip', type=Path, help='Guarda una copia del ZIP verificado para QA.')
    parser.add_argument('--verificar-zip', nargs=2, metavar=('ZIP', 'INDICE'), type=Path,
                        help='Verifica un ZIP local contra su índice firmado antes de instalarlo.')
    args = parser.parse_args()
    if args.verificar_zip and (args.aplicar or args.version or args.guardar_zip):
        parser.error('--verificar-zip es independiente de la descarga y la aplicación.')
    config = json.loads(args.config.read_text())
    if args.verificar_zip:
        release = verify_local_package(config, *args.verificar_zip)
        status = 'ZIP verificado'
    else:
        status, release = apply_delivery(config, Path(config['state_dir']), args.aplicar,
                                         version=args.version, archive_output=args.guardar_zip)
    print(f'{release["product"]} {release["version"]}: {status}')


if __name__ == '__main__':
    main()
