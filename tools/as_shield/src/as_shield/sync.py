"""Espejo Git de módulos completos, con historia independiente del código fuente."""
import argparse
import hashlib
import json
import os
import re
from urllib.parse import urlsplit
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile

from . import __version__
from .builder import build

STATE_PATH = '.as-shield/state.json'


class SyncError(ValueError):
    """Fallo de configuración, construcción o publicación."""


def git(repo, *args, check=True, env=None, stdout=None):
    """Ejecuta un comando Git dentro del repositorio indicado y comprueba su resultado."""
    result = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgSign=false',
                             '-c', 'core.autocrlf=false', '--literal-pathspecs', '-C', str(repo), *args],
                            stdout=stdout if stdout is not None else subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)
    if check and result.returncode:
        # Evita revelar URLs con credenciales en errores de los remotos.
        raise SyncError(f'Git falló en {args[0]} (código {result.returncode}); revise la configuración y los permisos')
    return result


def text(repo, *args):
    """Devuelve la salida de Git como texto sin los espacios de los extremos."""
    return git(repo, *args).stdout.decode().strip()


def repository_identity(value):
    """Normaliza URLs SSH/HTTPS para evitar usar accidentalmente el mismo origen."""
    # Compara repositorios por su identidad normalizada, aunque usen distintos formatos de URL.
    scp = re.fullmatch(r'(?:[^/@]+@)?([^/:]+):(.+)', value)
    if '://' in value:
        parsed = urlsplit(value)
        return (parsed.hostname or '', parsed.path.strip('/').removesuffix('.git'))
    if scp:
        return (scp.group(1).lower(), scp.group(2).strip('/').removesuffix('.git'))
    path = Path(value).resolve()
    result = git(path, 'rev-parse', '--absolute-git-dir', check=False)
    return ('local', result.stdout.decode().strip() if not result.returncode else str(path))


def relative_path(value):
    """Comprueba que la ruta pueda resolverse dentro del repositorio de origen."""
    # Comprueba los componentes antes de usar la ruta para buscar archivos.
    if not isinstance(value, str) or not value or '\\' in value:
        raise SyncError('Ruta de módulos inválida')
    path = PurePosixPath(value)
    if path.is_absolute() or '..' in path.parts or '.git' in path.parts:
        raise SyncError('Las rutas deben ser relativas y permanecer dentro del repositorio')
    return str(path)


def validate_config(config):
    """Comprueba las ramas, rutas y opciones necesarias para sincronizar."""
    # Verifica los campos requeridos antes de consultar ramas o construir módulos.
    required = ('source_id', 'source_branch', 'destination_branch')
    if not isinstance(config, dict) or any(not isinstance(config.get(k), str) or not config[k] for k in required):
        raise SyncError('Faltan source_id, source_branch o destination_branch')
    if not isinstance(config.get('allow_same_repository', False), bool):
        raise SyncError('allow_same_repository debe ser booleano')
    if config.get('allow_same_repository') and config['source_branch'] == config['destination_branch']:
        raise SyncError('La rama protegida debe ser diferente de la rama origen')
    for key in ('source_branch', 'destination_branch'):
        result = subprocess.run(['git', 'check-ref-format', 'refs/heads/' + config[key]], capture_output=True)
        if result.returncode:
            raise SyncError(f'Nombre de rama inválido: {key}')
    for key in ('module_roots', 'modules', 'preserve'):
        if not isinstance(config.get(key, []), list) or any(not isinstance(s, str) for s in config.get(key, [])):
            raise SyncError(f'{key} debe ser una lista de textos')
    if not config.get('module_roots') and not config.get('modules'):
        raise SyncError('Indique module_roots o modules; nunca se publica el repositorio entero automáticamente')
    for value in config.get('module_roots', []) + config.get('modules', []):
        relative_path(value)
    if config.get('bootstrap', 'tip') not in ('tip', 'history'):
        raise SyncError('bootstrap debe ser tip o history')
    if config.get('xas_licensing') is not None:
        from .licensing import xas_validate_policy
        xas_validate_policy(config['xas_licensing'])
    validator = config.get('validation_command')
    if validator is not None and (not isinstance(validator, list) or not validator or any(not isinstance(s, str) for s in validator)):
        raise SyncError('validation_command debe ser una lista no vacía, sin shell')


def xas_generator_hash():
    """Calcula la huella del generador para reconstruir la entrega si cambia la herramienta."""
    # Incluye los archivos que influyen en la entrega para detectar cambios de herramienta.
    xas_root = Path(__file__).resolve().parent
    xas_hash = hashlib.sha256()
    xas_paths = [xas_root / 'builder.py', xas_root / 'licensing.py']
    xas_paths += [xas_path for xas_path in (xas_root / 'odoo_client').rglob('*')
                  if xas_path.is_file() and '__pycache__' not in xas_path.parts and xas_path.suffix != '.pyc']
    for xas_path in sorted(xas_paths):
        xas_hash.update(xas_path.relative_to(xas_root).as_posix().encode() + b'\0' + xas_path.read_bytes())
    return xas_hash.hexdigest()


def configuration_hash(config):
    # Las credenciales y URLs de transporte no se guardan en los commits del cliente.
    """Calcula la huella de los ajustes que identifican esta entrega."""
    data = {key: config.get(key, default) for key, default in (
        ('source_id', None), ('source_branch', None), ('destination_branch', None),
        ('module_roots', []), ('modules', []), ('preserve', []), ('validation_command', None),
        ('allow_same_repository', False))}
    if config.get('xas_licensing') is not None:
        data['xas_licensing'] = config['xas_licensing']
    data.update(tool_version=__version__, python='.'.join(map(str, sys.version_info[:3])), cache_tag=sys.implementation.cache_tag)
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def extract_snapshot(source, commit, selected_paths, target):
    """Lee blobs Git exactos; respeta archivos que git archive excluiría por atributos."""
    # Lee el árbol del commit indicado en lugar de usar archivos del directorio de trabajo.
    target.mkdir()
    listing = git(source, 'ls-tree', '-r', '-z', commit, '--', *selected_paths).stdout
    with subprocess.Popen(['git', '-C', str(source), 'cat-file', '--batch'],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        try:
            for record in listing.split(b'\0'):
                if not record:
                    continue
                info, raw_path = record.split(b'\t', 1)
                mode, kind, oid = info.split()
                path = PurePosixPath(os.fsdecode(raw_path))
                if path.is_absolute() or '..' in path.parts or '.git' in path.parts:
                    raise SyncError('Git contiene una ruta no permitida')
                if kind != b'blob' or mode not in (b'100644', b'100755'):
                    raise SyncError('No se admiten symlinks ni submódulos en las carpetas seleccionadas')
                process.stdin.write(oid + b'\n')
                process.stdin.flush()
                header = process.stdout.readline().split()
                if len(header) != 3 or header[1] != b'blob':
                    raise SyncError('No se pudo leer un blob del commit')
                size = int(header[2])
                data = process.stdout.read(size)
                if len(data) != size or process.stdout.read(1) != b'\n':
                    raise SyncError('Blob Git incompleto')
                destination = target.joinpath(*path.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
                destination.chmod(0o755 if mode == b'100755' else 0o644)
        finally:
            process.stdin.close()
        if process.wait():
            raise SyncError('Falló la lectura del contenido Git')


def find_modules(snapshot, config):
    """Localiza las carpetas de módulos con manifiesto en la revisión extraída."""
    modules = set()
    for name in config.get('modules', []):
        path = snapshot / relative_path(name)
        if (path / '__manifest__.py').is_file():
            modules.add(path)
        elif path.exists():
            raise SyncError(f'La carpeta seleccionada perdió su manifiesto: {name}')
    for name in config.get('module_roots', []):
        root = snapshot / relative_path(name)
        # Un nivel: evita incorporar por accidente módulos anidados o dependencias ajenas.
        modules.update(p.parent for p in root.glob('*/__manifest__.py'))
    names = [path.name for path in modules]
    if any(not name.isidentifier() for name in names):
        raise SyncError('Los módulos deben tener nombres técnicos Python válidos')
    if len(names) != len(set(names)):
        raise SyncError('Hay módulos distintos con el mismo nombre técnico')
    return sorted(modules)


def sync(source_repo, config, output, destination=None, publish=False, xas_private_state=None):
    """Construye las revisiones pendientes, valida la entrega y actualiza el punto de avance al publicar."""
    validate_config(config)
    source_repo, output = Path(source_repo).resolve(), Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise SyncError('La carpeta de ejecución debe ser nueva')
    if text(source_repo, 'rev-parse', '--is-shallow-repository') != 'false':
        raise SyncError('Se necesita el historial completo del origen; use fetch-depth: 0')
    head = text(source_repo, 'rev-parse', '--verify', 'refs/heads/' + config['source_branch'] + '^{commit}')
    remote = destination or config.get('destination_repository')
    if remote is not None and (not isinstance(remote, str) or not remote or remote.startswith('-')):
        raise SyncError('Destino Git inválido')
    if publish and not remote:
        raise SyncError('La publicación requiere un repositorio destino')
    if remote:
        identity = repository_identity(remote)
        origin = git(source_repo, 'remote', 'get-url', 'origin', check=False)
        same_repository = identity == repository_identity(str(source_repo)) or (not origin.returncode and identity == repository_identity(origin.stdout.decode().strip()))
        if same_repository and not config.get('allow_same_repository', False):
            raise SyncError('Use un repositorio separado del origen o habilite allow_same_repository explícitamente')
        if same_repository and config['source_branch'] == config['destination_branch']:
            raise SyncError('La rama protegida debe ser diferente de la rama origen')
        if identity[0] == 'local':
            remote = str(Path(remote).resolve())
    fingerprint = configuration_hash(config)
    xas_code_hash = xas_generator_hash()
    output.mkdir(parents=True)
    mirror = output / 'repository'
    mirror.mkdir()
    git(mirror, 'init', '--initial-branch=' + config['destination_branch'])
    git(mirror, 'config', 'user.name', 'AS Shield')
    git(mirror, 'config', 'user.email', 'as-shield@localhost')
    previous = None
    checkpoint = None
    if remote:
        git(mirror, 'remote', 'add', 'destination', remote)
        ref = 'refs/heads/' + config['destination_branch']
        advertised = git(mirror, 'ls-remote', '--exit-code', 'destination', ref, check=False)
        if advertised.returncode not in (0, 2):
            raise SyncError('No se pudo consultar el destino; revise acceso y credenciales')
        if advertised.returncode == 0:
            git(mirror, 'fetch', '--no-tags', 'destination', ref)
            previous = text(mirror, 'rev-parse', 'FETCH_HEAD')
            raw = git(mirror, 'show', previous + ':' + STATE_PATH, check=False)
            # Prefiere el estado privado. El estado de la entrega cubre formatos anteriores.
            xas_external = Path(xas_private_state) if xas_private_state else None
            if xas_external and xas_external.exists():
                xas_state_raw = xas_external.read_bytes()
            elif not raw.returncode:
                xas_state_raw = raw.stdout
            else:
                raise SyncError('Falta el checkpoint privado de esta entrega; no se sobrescribirá el destino')
            try:
                state = json.loads(xas_state_raw)
            except (ValueError, TypeError) as exc:
                raise SyncError('Estado del espejo inválido') from exc
            if not isinstance(state, dict) or state.get('schema') != 1:
                raise SyncError('Estado del espejo inválido')
            if state.get('configuration_hash') != fingerprint:
                raise SyncError('Cambió la configuración, la herramienta o Python; use una rama destino nueva o revise la migración')
            if xas_external and xas_external.exists() and state.get('destination_commit') != previous:
                raise SyncError('El destino cambió sin actualizar el checkpoint privado; revise la recuperación antes de continuar')
            checkpoint = state.get('source_commit')
            if not isinstance(checkpoint, str) or not checkpoint.isalnum() or len(checkpoint) not in (40, 64):
                raise SyncError('Punto de sincronización inválido')
            if f'Source-Commit: {checkpoint}' not in text(mirror, 'log', '-1', '--format=%B', previous).splitlines():
                raise SyncError('La rama destino tiene cambios manuales; se detiene la sincronización')
            git(mirror, 'update-ref', 'refs/heads/' + config['destination_branch'], previous)
            git(mirror, 'read-tree', previous)
            git(mirror, 'checkout-index', '--all', '--force')
    report = {'source_id': config['source_id'], 'source_head': head, 'destination_branch': config['destination_branch'],
              'previous_destination': previous, 'published': False, 'mappings': [], 'validation': 'custom' if config.get('validation_command') else 'compile-only'}
    if checkpoint:
        if git(source_repo, 'cat-file', '-e', checkpoint + '^{commit}', check=False).returncode:
            raise SyncError('El origen no contiene el último commit sincronizado; revise historial completo o force-push')
        forward = git(source_repo, 'merge-base', '--is-ancestor', checkpoint, head, check=False).returncode == 0
        if not forward:
            if git(source_repo, 'merge-base', '--is-ancestor', head, checkpoint, check=False).returncode == 0:
                report['status'] = 'stale-or-rewound-source'
                (output / 'sync-report.json').write_text(json.dumps(report, indent=2))
                return report
            raise SyncError('El historial origen fue reescrito; no se reescribirá la historia del cliente')
        revisions = text(source_repo, 'rev-list', '--reverse', '--topo-order', checkpoint + '..' + head).splitlines()
    elif config.get('bootstrap', 'tip') == 'history':
        revisions = text(source_repo, 'rev-list', '--reverse', '--topo-order', head).splitlines()
    else:
        revisions = [head]
    # Reconstruye la entrega si cambia el generador, incluso con el mismo commit de origen.
    xas_runtime_refresh = bool(checkpoint and not revisions and state.get('xas_generator_hash') != xas_code_hash)
    if xas_runtime_refresh:
        revisions = [head]
        report['xas_runtime_refresh'] = True
    # Reconstruye las revisiones desde Git y valida todas antes de publicar.
    for commit in revisions:
        with tempfile.TemporaryDirectory(prefix='snapshot-', dir=output) as tmp:
            temporary = Path(tmp)
            snapshot = temporary / 'source'
            extract_snapshot(source_repo, commit, sorted(set(config.get('module_roots', []) + config.get('modules', []))), snapshot)
            modules = find_modules(snapshot, config)
            if not checkpoint and not report['mappings'] and not modules:
                raise SyncError('La primera versión no contiene módulos seleccionados; revise rutas o use bootstrap tip')
            release = temporary / 'release'
            build(modules, release, preserve=config.get('preserve', []), xas_licensing=config.get('xas_licensing'))
            validator = config.get('validation_command')
            if validator:
                replacements = {'{release}': str(release), '{source_commit}': commit}
                command = [replacements.get(arg, arg) for arg in validator]
                with (output / ('validation-' + commit + '.log')).open('wb') as log:
                    result = subprocess.run(command, cwd=release, stdout=log, stderr=subprocess.STDOUT)
                if result.returncode:
                    raise SyncError(f'Falló la validación del commit {commit}; no se publicó ningún commit de esta ejecución')
            # Reemplaza el contenido para reflejar también los archivos eliminados del origen.
            for path in mirror.iterdir():
                if path.name == '.git':
                    continue
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
            for path in release.iterdir():
                if xas_private_state and path.name in ('build-report.json', '.as-shield'):
                    continue
                if path.is_dir():
                    shutil.copytree(path, mirror / path.name)
                else:
                    shutil.copy2(path, mirror / path.name)
            state = {'schema': 1, 'source_id': config['source_id'], 'source_branch': config['source_branch'],
                     'source_commit': commit, 'configuration_hash': fingerprint, 'tool_version': __version__, 'xas_generator_hash': xas_code_hash}
            if not xas_private_state:
                state_file = mirror / STATE_PATH
                state_file.parent.mkdir(parents=True, exist_ok=True)
                state_file.write_text(json.dumps(state, indent=2) + '\n')
            git(mirror, 'add', '--all', '--force')
            message = f'shield: mirror {commit[:12]}\n\nSource-Commit: {commit}\nSource-Branch: {config["source_branch"]}\n'
            if xas_runtime_refresh:
                message = '[FIX] delivery: update protected runtime\n\nSource-Commit: ' + commit + '\nSource-Branch: ' + config['source_branch'] + '\n'
            date = text(source_repo, 'show', '-s', '--format=%cI', commit)
            env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date,
                       GIT_AUTHOR_NAME='AS Shield', GIT_AUTHOR_EMAIL='as-shield@localhost',
                       GIT_COMMITTER_NAME='AS Shield', GIT_COMMITTER_EMAIL='as-shield@localhost')
            git(mirror, 'commit', '--allow-empty', '--no-gpg-sign', '-m', message, env=env)
            report['mappings'].append({'source': commit, 'destination': text(mirror, 'rev-parse', 'HEAD')})
    xas_cleanup = bool(xas_private_state and not revisions and previous and ((mirror / STATE_PATH).exists() or (mirror / 'build-report.json').exists()))
    if xas_cleanup:
        shutil.rmtree(mirror / '.as-shield', ignore_errors=True)
        (mirror / 'build-report.json').unlink(missing_ok=True)
        git(mirror, 'add', '--all', '--force')
        git(mirror, 'commit', '--no-gpg-sign', '-m', '[IMP] delivery: keep administration metadata private\n\nSource-Commit: ' + checkpoint + '\nSource-Branch: ' + config['source_branch'] + '\n')
    if revisions or xas_cleanup:
        report['destination_head'] = text(mirror, 'rev-parse', 'HEAD')
        if publish:
            ref = 'refs/heads/' + config['destination_branch']
            # Compare-and-swap: una ejecución concurrente nunca pisa un avance ajeno.
            git(mirror, 'push', '--force-with-lease=' + ref + ':' + (previous or ''), 'destination', 'HEAD:' + ref)
            report['published'] = True
    report['status'] = 'generated' if revisions or xas_cleanup else 'up-to-date'
    # Guarda el punto de avance privado después de publicar, mediante reemplazo atómico.
    if xas_private_state and publish:
        state['destination_commit'] = report.get('destination_head', previous)
        xas_state_path = Path(xas_private_state)
        xas_state_path.parent.mkdir(parents=True, exist_ok=True)
        xas_temporary = xas_state_path.with_suffix('.tmp')
        xas_temporary.write_text(json.dumps(state, indent=2) + '\n')
        os.replace(xas_temporary, xas_state_path)
    (output / 'sync-report.json').write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    """Lee la configuración del comando y ejecuta la sincronización solicitada."""
    # Separa la lectura de argumentos de la operación que ejecuta el comando.
    parser = argparse.ArgumentParser(description='Genera un commit protegido por cada commit nuevo, sin compartir la historia fuente')
    parser.add_argument('--source-repo', required=True)
    parser.add_argument('--config', required=True)
    parser.add_argument('--output', required=True, help='Carpeta nueva para esta ejecución y su repositorio revisable')
    parser.add_argument('--destination', default=os.environ.get('SHIELD_DESTINATION_URL'))
    parser.add_argument('--xas-private-state', help='Checkpoint guardado sólo en el repositorio privado de ADMIN; omite informes y metadatos de la entrega')
    parser.add_argument('--publish', action='store_true', help='Publicar después de generar y validar todo el lote')
    args = parser.parse_args()
    try:
        config = json.loads(Path(args.config).read_text())
        report = sync(args.source_repo, config, args.output, args.destination, args.publish, xas_private_state=args.xas_private_state)
    except (ValueError, OSError, SyntaxError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1
    print(json.dumps({'status': report['status'], 'commits': len(report['mappings']), 'published': report['published']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
