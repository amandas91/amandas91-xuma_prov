"""Trabajador independiente de Odoo. El bloqueo del sistema se libera si termina el proceso."""

# El trabajador tiene una cola por servicio y conserva el bloqueo mientras vive.
# Procesa entregas fuera de los procesos que atienden HTTP y el cron.
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
import types

import psutil

_logger = logging.getLogger(__name__)


def write_json(path, value):
    """Publica la solicitud completa incluso si dos bases la generan simultáneamente."""
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as output:
        json.dump(value, output)
    os.replace(output.name, path)


def context():
    """La cola permanece en disco cuando se reinicia el mismo servicio."""
    from odoo.service import server
    from odoo.tools import config
    from .identity import _xas_identity_path

    if not server.server or config['stop_after_init']:
        return None
    master = psutil.Process(server.server.pid)
    identity = _xas_identity_path().absolute()
    key = hashlib.sha256(str((os.path.realpath(config.rcfile), config['http_port'])).encode()).hexdigest()[:20]
    root = identity.parent / 'workers' / key
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root, master, identity


def ensure():
    """El proceso se separa de Terminal y del cron que lo creó. flock evita duplicados."""
    instance = context()
    if not instance:
        return
    root, master, identity = instance
    with (root / 'worker.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        # El hijo hereda la misma descripción de archivo. No hay intervalo entre
        # comprobar y adquirir el bloqueo, incluso con varias bases instalándose.
        with (root / 'worker.log').open('a') as log:
            subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), str(root), str(master.pid),
                 str(master.create_time()), str(identity), str(lock.fileno())],
                pass_fds=(lock.fileno(),), start_new_session=True, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT)


def after_install():
    """Una falla del sistema operativo queda registrada y el cron vuelve a intentarlo."""
    try:
        ensure()
    except Exception:
        _logger.exception('AS Shield no pudo iniciar el trabajador de entregas')


def enqueue(project):
    """Guarda una petición por proyecto. El trabajador vuelve a leer el catálogo local."""
    ensure()
    instance = context()
    if instance is None:
        raise ValueError('Se requiere un servicio Odoo activo para aplicar entregas.')
    root = instance[0]
    (root / (project + '.request')).touch(mode=0o600)


def run(root, master, identity):
    # Carga únicamente los verificadores empaquetados. Importar el __init__ del
    # addon aquí inicializaría Odoo antes de leer la configuración del servicio.
    """Procesa la cola del servicio hasta que termina el proceso principal de Odoo."""
    package = types.ModuleType('shield_runtime')
    package.__path__ = [str(Path(__file__).resolve().parent)]
    sys.modules[package.__name__] = package
    from shield_runtime.update import apply_delivery

    while master.is_running() and master.status() != psutil.STATUS_ZOMBIE:
        # .working sobrevive a una interrupción. Una nueva solicitud recibida
        # durante la descarga queda en .request para la siguiente vuelta.
        projects = {path.stem for suffix in ('*.request', '*.working') for path in root.glob(suffix)}
        for project in sorted(projects):
            if not master.is_running():
                return
            request = root / (project + '.working')
            if not request.exists():
                (root / (project + '.request')).replace(request)
            if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', project):
                continue
            try:
                config = json.loads((identity.parent / (project + '.sftp.json')).read_text())
                policy = json.loads(Path(__file__).with_name('xas_catalog.json').read_text())[project]
                if config['project'] != project or config['public_key'] != policy['xas_public_key']:
                    raise ValueError('El proyecto o la llave no coincide con el catálogo local.')
                configured = identity.parent / (project + '.apply.json')
                if configured.is_file():
                    config['apply_command'] = json.loads(configured.read_text())['apply_command']
                else:
                    # El proceso auxiliar usa solo el comando de arranque local. El
                    # ZIP firmado nunca decide qué ejecutable o servicio arrancar.
                    from shield_runtime.local_apply import detect
                    try:
                        launch = detect(master)
                    except ValueError:
                        # Los servicios con otro supervisor conservan la descarga
                        # verificada hasta contar con su coordinador de aplicación.
                        status, release = apply_delivery(config, root / project, False, keep_download=True)
                        write_json(root / (project + '.result'), [
                            'ZIP verificado. Falta configurar el coordinador del servicio.', release['version']])
                        request.unlink(missing_ok=True)
                        continue
                    write_json(root / 'launch.json', launch)
                    config['apply_command'] = shlex.join([
                        sys.executable, str(Path(__file__).with_name('local_apply.py')),
                        str(root / 'launch.json')])
                state = identity.parent / (project + '.service-updates')
                status, release = apply_delivery(config, state, True)
                write_json(root / (project + '.result'), [status, release['version']])
            except Exception:
                _logger.exception('Falló la entrega de %s', project)
                write_json(root / (project + '.result'), ['Error de instalación. Consulta worker.log', ''])
            request.unlink(missing_ok=True)
        time.sleep(2)


if __name__ == '__main__':
    # Mantener abierto el descriptor heredado es lo que identifica al trabajador
    # vivo. Si el PID ya fue reciclado, jamás se adopta el proceso nuevo.
    directory, pid, birth, location, descriptor = sys.argv[1:]
    with os.fdopen(int(descriptor), 'a'):
        parent = psutil.Process(int(pid))
        if parent.create_time() == float(birth):
            run(Path(directory), parent, Path(location))
