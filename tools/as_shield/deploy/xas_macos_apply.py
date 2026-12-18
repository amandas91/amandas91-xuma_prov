"""Aplica una entrega de módulos a todas las bases de un servicio local de Odoo."""
import argparse
import ast
import json
from http.cookiejar import CookieJar
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import time
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, build_opener

import psycopg2


def installed(connection_args, database, modules):
    """Obtiene los módulos instalados en una base que pertenece al servicio."""
    with psycopg2.connect(dbname=database, **connection_args) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT to_regclass('public.ir_module_module')")
        if not cursor.fetchone()[0]:
            return {}
        cursor.execute("SELECT name, latest_version FROM ir_module_module "
                       "WHERE name = ANY(%s) AND state = 'installed'", (list(modules),))
        return dict(cursor.fetchall())


def main():
    """Identifica las bases afectadas, instala la entrega y verifica el servicio."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config', type=Path)
    parser.add_argument('incoming', type=Path)
    parser.add_argument('index', type=Path)
    parser.add_argument('--inventory', action='store_true')
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    manifest = json.loads(args.index.read_text())['manifest']
    label = config['service']
    plist = Path.home() / 'Library' / 'LaunchAgents' / (label + '.plist')
    # Lee los argumentos reales del servicio para reutilizar su configuración y sus rutas.
    spec = plistlib.loads(plist.read_bytes())
    service_args = spec['ProgramArguments']
    config_arg = next(value for value in service_args if value.startswith('--config='))
    db_filter = next(value.split('=', 1)[1] for value in service_args if value.startswith('--db-filter='))
    if '%h' in db_filter or '%d' in db_filter:
        raise ValueError('El actualizador requiere un filtro de bases independiente del dominio.')
    managed = config['modules']
    delivered = manifest['modules']
    if not delivered or any(module not in managed for module in delivered):
        raise ValueError('La entrega incluye módulos ajenos a este servicio.')
    health = config['health_url']
    if not health.startswith('http://127.0.0.1:'):
        raise ValueError('La comprobación debe apuntar al servicio local.')
    python = service_args[1]
    versions = {}
    # Consulta las bases disponibles en PostgreSQL y aplica el mismo filtro de Odoo.
    with psycopg2.connect(dbname='postgres', **config['postgres']) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT datname FROM pg_database WHERE datallowconn AND NOT datistemplate ORDER BY datname")
        databases = [row[0] for row in cursor if re.match(db_filter, row[0])]
    for module in delivered:
        manifest_path = args.incoming / module / '__manifest__.py'
        versions[module] = ast.literal_eval(manifest_path.read_text())['version']
    # Una base entra en la actualización si ya tiene instalado algún módulo de la entrega.
    targets = {}
    for database in databases:
        current = installed(config['postgres'], database, delivered)
        if current:
            targets[database] = current
    if not targets:
        raise ValueError('Ninguna base del servicio tiene instalados los módulos entregados.')
    # Revisa todas las bases antes de tocar archivos. Una versión anterior detiene la entrega.
    for current in targets.values():
        for module, version in current.items():
            if not version or tuple(map(int, version.split('.'))) > tuple(map(int, versions[module].split('.'))):
                raise ValueError(f'La entrega reduciría la versión de {module}.')

    if args.inventory:
        for database, modules in targets.items():
            print(database, ', '.join(f'{name} {version} → {versions[name]}'
                                     for name, version in modules.items()))
        return

    # Si hay otro Odoo atendiendo el mismo puerto, no es posible garantizar
    # que todas estas bases queden fuera de servicio durante la actualización.
    domain = f'gui/{os.getuid()}'
    service = subprocess.check_output(['launchctl', 'print', f'{domain}/{label}'], text=True)
    pid = re.search(r'^\s*pid = (\d+)$', service, re.MULTILINE)
    listeners = subprocess.check_output(
        ['lsof', '-nP', f'-iTCP:{urlsplit(health).port}', '-sTCP:LISTEN', '-Fp'], text=True)
    pids = {line[1:] for line in listeners.splitlines() if line.startswith('p')}
    if not pid or pids != {pid[1]}:
        raise ValueError('Hay otro proceso atendiendo el puerto de Odoo. No se sustituyeron los módulos.')

    # Copia los módulos verificados a su carpeta definitiva antes de detener Odoo.
    release = Path(config['releases']) / manifest['version']
    release.mkdir(mode=0o700, parents=True)
    for module in delivered:
        if not Path(managed[module]).is_symlink():
            raise ValueError(f'La ruta activa de {module} debe ser un enlace del servicio.')
        shutil.copytree(args.incoming / module, release / module)
    subprocess.run(['launchctl', 'bootout', f'{domain}/{label}'], check=True)
    # El coordinador corre desde el trabajador de cron, fuera del proceso HTTP detenido.
    # Cambia los enlaces del servicio sin modificar las carpetas de la versión anterior.
    for module in delivered:
        active = Path(managed[module])
        staged = active.with_name('.' + active.name + '.next')
        staged.symlink_to(release / module, target_is_directory=True)
        staged.replace(active)
    env = dict(os.environ, **spec.get('EnvironmentVariables', {}))
    # Ejecuta la actualización sin HTTP ni cron y comprueba la versión real en cada base.
    # Si alguna falla, el servicio HTTP queda detenido y el actualizador conserva el estado pendiente.
    for database, modules in targets.items():
        log = release / f'{database}.log'
        with log.open('w') as output:
            subprocess.run(
                [*service_args[:3], config_arg, '-d', database, '-u', ','.join(modules),
                 '--stop-after-init', '--no-http', '--workers=0', '--max-cron-threads=0'],
                env=env, stdout=output, stderr=subprocess.STDOUT, check=True)
        actual = installed(config['postgres'], database, modules)
        if actual != {module: versions[module] for module in modules}:
            raise ValueError(f'Odoo no confirmó la versión esperada en {database}.')
        print(f'{database}: módulos actualizados')
    # Arranca Odoo después de verificar todas las bases. Conserva la cookie al seguir
    # la redirección con la que Odoo selecciona la base durante la comprobación HTTP.
    subprocess.run(['launchctl', 'bootstrap', domain, str(plist)], check=True)
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    for attempt in range(20):
        try:
            with opener.open(health, timeout=3):
                return
        except OSError:
            if attempt == 19:
                raise
            time.sleep(1)


if __name__ == '__main__':
    main()
