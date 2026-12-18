"""Instala módulos de una entrega firmada en un Odoo iniciado desde Terminal."""

# Coordinador para Odoo iniciado desde Terminal. Detecta el proceso, prepara
# los addons, actualiza las bases afectadas y comprueba que Odoo vuelve a responder.
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import psutil


def detect(master):
    """Reconoce el arranque directo con pyenv/venv. Un supervisor requiere su propio coordinador."""
    args = master.cmdline()
    cwd = Path(master.cwd())
    # El modo inicial soportado es el comando local python odoo-bin -c odoo.conf.
    # Rechazar comandos de migración e instalaciones gestionadas evita reejecutar
    # una operación puntual o competir por el puerto con otro supervisor.
    if (len(args) != 4 or Path(args[1]).name != 'odoo-bin' or args[2] not in ('-c', '--config')
            or not (master.terminal() or os.environ.get('XAS_SHIELD_DIRECT_SERVER') == '1')):
        raise ValueError('El servicio requiere un coordinador configurado para su comando de arranque.')
    config = (cwd / args[3]).resolve(strict=True)
    info = config.stat()
    return dict(pid=master.pid, birth=master.create_time(), python=sys.executable,
                config_revision=[info.st_mtime_ns, info.st_size],
                binary=str((cwd / args[1]).resolve(strict=True)), cwd=str(cwd),
                config=str(config))


def apply(spec, incoming, index):
    """Aplica una entrega ya verificada al Odoo local y a sus bases afectadas.

    `spec` describe el proceso en ejecución y su configuración. `incoming`
    contiene los addons extraídos y `index` señala los módulos de la entrega.
    El llamador solo registra la entrega como aplicada si esta función termina
    correctamente, incluida la comprobación HTTP del servicio reiniciado.
    """
    # Carga la copia de Odoo que ejecuta el servicio. Su configuración
    # determina las rutas de addons y la conexión de PostgreSQL.
    sys.path.insert(0, str(Path(spec['binary']).parent))
    from odoo import sql_db
    from odoo.modules.module import get_module_path, initialize_sys_path
    from odoo.service.db import list_dbs
    from odoo.tools import config

    config.parse_config(['-c', spec['config']])
    initialize_sys_path()
    # Si cambió la configuración desde que se detectó el servicio, detiene
    # la operación antes de actuar sobre archivos o bases distintos.
    original = os.stat(spec['config'])
    if (original.st_mtime_ns, original.st_size) != tuple(spec['config_revision']):
        raise ValueError('Cambió el archivo de configuración de Odoo durante la actualización.')
    # Aplica el alcance configurado. El actualizador no tiene una petición
    # web de la cual obtener el dominio para resolver un filtro dinámico.
    pattern = config['dbfilter'] or '.*'
    if '%' in pattern:
        raise ValueError('El filtro de bases depende del dominio HTTP.')
    names = json.loads(index.read_text())['manifest']['modules']
    targets = {}
    allowed = set((config['db_name'] or '').split(',')) - {''}
    for db in list_dbs(force=True):
        if not re.match(pattern, db) or (allowed and db not in allowed):
            continue
        # Cada base aporta únicamente los módulos de la entrega que ya tiene
        # instalados. La consulta de existencia descarta bases ajenas a Odoo.
        with sql_db.db_connect(db).cursor() as cr:
            cr.execute("SELECT to_regclass('public.ir_module_module')")
            if cr.fetchone()[0]:
                cr.execute("SELECT name, latest_version FROM ir_module_module "
                           "WHERE name = ANY(%s) AND state = 'installed'", (names,))
                versions = dict(cr.fetchall())
                if versions:
                    targets[db] = versions
    if not targets:
        raise ValueError('Ninguna base del servicio tiene instalados los módulos de la entrega.')

    # La fecha de creación evita operar sobre un PID que el sistema reutilizó.
    # Repetir la detección también comprueba el comando y su configuración.
    master = psutil.Process(spec['pid'])
    if master.create_time() != spec['birth'] or detect(master) != spec:
        raise ValueError('Cambió el proceso de Odoo durante la revisión.')
    base_command = [spec['python'], spec['binary'], '-c', spec['config']]
    staged = {}
    expected = {}
    completed = False
    try:
        # Cada temporal está en el mismo volumen que el addon. La carpeta previa
        # se conserva hasta el final del cambio para poder revertir un rename fallido.
        for name in sorted({name for modules in targets.values() for name in modules}):
            # Lee el manifiesto como datos. El código del addon se carga
            # posteriormente en Odoo durante la actualización de cada base.
            version = ast.literal_eval((incoming / name / '__manifest__.py').read_text())['version']
            if any(tuple(map(int, versions[name].split('.'))) > tuple(map(int, version.split('.')))
                   for versions in targets.values() if name in versions):
                raise ValueError('La entrega reduciría la versión de ' + name)
            expected[name] = version
            # Resuelve el addon con el mismo orden de búsqueda que Odoo.
            # Prepara la copia nueva en el disco donde vive esa carpeta para que el
            # intercambio posterior sea un renombrado en el mismo volumen.
            active = Path(get_module_path(name) or '')
            if not active.is_absolute() or active.name != name:
                raise ValueError('No se encontró la carpeta activa de ' + name)
            temp = Path(tempfile.mkdtemp(prefix='.shield-', dir=active.parent))
            staged[name] = (active, temp)
            shutil.copytree(incoming / name, temp / 'new')

        # Verifica que el puerto realmente pertenezca a este proceso. Jamás se
        # detiene un PID elegido solamente por número de puerto o nombre.
        port = config['http_port']
        if not any(c.status == psutil.CONN_LISTEN and c.laddr.port == port
                   for c in master.connections(kind='inet')):
            raise ValueError('El proceso detectado no atiende el puerto configurado.')
        # Odoo debe salir antes de mover archivos compartidos por sus bases.
        # Si no sale dentro del plazo, no se intercambian las carpetas.
        master.terminate()
        master.wait(timeout=120)
        env = dict(os.environ, XAS_SHIELD_DIRECT_SERVER='1')
        try:
            try:
                for active, temp in staged.values():
                    # Aparta la carpeta activa y publica la copia nueva en
                    # exactamente la ruta que resolverá Odoo al arrancar.
                    active.rename(temp / 'old')
                    (temp / 'new').rename(active)
            except OSError:
                # Todavía no se migró ninguna base. Revierte todas las carpetas
                # intercambiadas, incluidas las anteriores a la que falló.
                for active, temp in reversed(list(staged.values())):
                    old = temp / 'old'
                    if os.path.lexists(old):
                        if os.path.lexists(active):
                            active.rename(temp / 'new')
                        old.rename(active)
                raise
            # El proceso -u usa el mismo intérprete, configuración y directorio.
            # Se comprueba PostgreSQL porque un código de salida cero por sí solo
            # no acredita que Odoo haya migrado todos los módulos solicitados.
            # Cada proceso temporal actualiza solo sus módulos instalados.
            # Los indicadores deshabilitan HTTP y cron para evitar que atienda
            # solicitudes o dispare nuevas entregas durante la migración.
            for db, modules in targets.items():
                subprocess.run([*base_command, '-d', db, '-u', ','.join(modules),
                                '--no-http', '--workers=0', '--max-cron-threads=0',
                                '--stop-after-init'], check=True, cwd=spec['cwd'])
                with sql_db.db_connect(db).cursor() as cr:
                    cr.execute("SELECT name, latest_version FROM ir_module_module "
                               "WHERE name = ANY(%s) AND state = 'installed'", (list(modules),))
                    if dict(cr.fetchall()) != {name: expected[name] for name in modules}:
                        raise ValueError('Odoo no confirmó la actualización de ' + db)
        finally:
            # También intenta recuperar el servicio cuando una migración falla.
            # El verificador mantiene pending.json hasta que la entrega sea confirmada.
            subprocess.Popen(base_command, cwd=spec['cwd'], env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL)
        # Popen solo confirma que se creó el proceso. Espera además a que
        # Odoo responda por HTTP antes de informar éxito al trabajador.
        interface = config['http_interface']
        host = interface if interface not in ('', False, '0.0.0.0') else '127.0.0.1'
        for attempt in range(60):
            try:
                with urllib.request.urlopen(f'http://{host}:{port}/web/login', timeout=3):
                    break
            except OSError:
                if attempt == 59:
                    raise
                time.sleep(1)
        completed = True
    finally:
        # Tras confirmar el servicio, limpia las carpetas temporales. Si hubo
        # una falla después del intercambio, conserva las carpetas anteriores
        # para diagnóstico. Una migración fallida no revierte PostgreSQL.
        for active, temp in staged.values():
            if completed or not os.path.lexists(temp / 'old'):
                shutil.rmtree(temp)


if __name__ == '__main__':
    spec_file, incoming, index = map(Path, sys.argv[1:])
    apply(json.loads(spec_file.read_text()), incoming, index)
