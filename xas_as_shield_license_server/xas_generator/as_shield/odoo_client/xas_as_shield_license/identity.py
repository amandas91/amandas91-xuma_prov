"""Identidad y secreto privados, fuera de PostgreSQL y del almacén de adjuntos de Odoo."""

# La identidad privada, el secreto local y la clave para SFTP se gestionan en
# el sistema de archivos. Así una copia de PostgreSQL no traslada la identidad.
import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import socket
import tempfile
import uuid
import fcntl
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from .protocol import xas_b64, xas_unb64


def _xas_identity_path():
    """Obtiene la ruta de identidad configurada o la ubicación predeterminada de Odoo."""
    from odoo.tools import config
    return Path(os.environ.get('XAS_SHIELD_IDENTITY_FILE') or
                (Path(config['data_dir']) / 'xas_shield' / 'installation.json'))


def xas_load_installation_secret():
    """Genera o recupera el secreto de esta identidad y lo carga en el proceso de Odoo."""
    variable = 'XAS_SHIELD_INSTALLATION_SECRET'
    # Si el servicio ya suministra el secreto, se conserva ese valor.
    if variable in os.environ:
        return

    # La ruta de identidad determina dónde guardar el secreto entre reinicios.
    path = _xas_identity_path().with_suffix('.secret')
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        # Publica el temporal completo con un enlace atómico. Si otro proceso
        # ya publicó su archivo, se lee el valor que quedó guardado.
        with tempfile.NamedTemporaryFile(dir=path.parent) as candidate:
            candidate.write((secrets.token_hex(32) + '\n').encode('ascii'))
            candidate.flush()
            os.fsync(candidate.fileno())
            try:
                os.link(candidate.name, path)
            except FileExistsError:
                pass
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)

    with os.fdopen(descriptor, encoding='ascii') as secret_file:
        attributes = os.fstat(secret_file.fileno())
        if attributes.st_uid != os.geteuid() or attributes.st_mode & 0o077:
            raise ValueError('El secreto AS Shield requiere propietario del servicio y permisos 0600')
        secret = secret_file.read(66).strip()
    if len(secret) != 64 or any(character not in '0123456789abcdefABCDEF' for character in secret):
        raise ValueError('El secreto AS Shield guardado debe contener 32 bytes en hexadecimal')
    # El archivo conserva el valor entre reinicios. La variable dura lo que el proceso.
    os.environ.setdefault(variable, secret)


def xas_identity(xas_path=None, xas_machine=None):
    """Carga la clave Ed25519 y calcula el identificador público de la instalación."""
    # Resuelve la ruta y toma un bloqueo de archivo para que cada instalación conserve una sola identidad.
    if xas_path is None:
        xas_path = _xas_identity_path()
    xas_path = Path(xas_path)
    xas_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(str(xas_path) + '.lock', 'a') as xas_lock:
        fcntl.flock(xas_lock, fcntl.LOCK_EX)
        try:
            xas_fd = os.open(xas_path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            xas_key = Ed25519PrivateKey.generate()
            xas_raw = xas_key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
            xas_fd = os.open(xas_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(xas_fd, 'w') as xas_file:
                json.dump({'xas_private_key': xas_b64(xas_raw)}, xas_file)
                xas_file.flush()
                os.fsync(xas_file.fileno())
            xas_fd = os.open(xas_path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(xas_fd) as xas_file:
            xas_stat = os.fstat(xas_file.fileno())
            if xas_stat.st_uid != os.geteuid() or xas_stat.st_mode & 0o077:
                raise ValueError('La identidad AS Shield requiere propietario del servicio y permisos 0600')
            xas_key = Ed25519PrivateKey.from_private_bytes(xas_unb64(json.load(xas_file)['xas_private_key']))
    if xas_machine is None:
        xas_machine = ''
        for xas_source in ('/etc/machine-id', '/var/lib/dbus/machine-id'):
            try:
                xas_machine = Path(xas_source).read_text().strip()
            except OSError:
                continue
            if xas_machine:
                break
    xas_fingerprint = hashlib.sha256(xas_machine.encode()).hexdigest()
    xas_public = xas_b64(xas_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))
    xas_id = hashlib.sha256((xas_public + ':' + xas_fingerprint).encode()).hexdigest()
    xas_mac = uuid.getnode()
    return xas_key, {'xas_installation_id': xas_id, 'xas_installation_key': xas_public, 'xas_machine': xas_fingerprint, 'xas_hostname': socket.gethostname()[:200], 'xas_mac': '' if (xas_mac >> 40) & 1 else ':'.join(f'{(xas_mac >> xas_shift) & 255:02x}' for xas_shift in range(40, -1, -8))}


def xas_sftp_identity():
    """Conserva una llave SSH independiente de la identidad de licenciamiento."""
    path = _xas_identity_path().with_suffix('.sftp')
    # El directorio queda fuera de la base y del filestore.
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        key = Ed25519PrivateKey.generate()
        with tempfile.NamedTemporaryFile(dir=path.parent) as candidate:
            candidate.write(key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                serialization.NoEncryption()))
            candidate.flush()
            os.fsync(candidate.fileno())
            try:
                os.link(candidate.name, path)
            except FileExistsError:
                pass
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stored:
        mode = os.fstat(stored.fileno())
        if mode.st_uid != os.geteuid() or mode.st_mode & 0o077:
            raise ValueError('La llave SFTP requiere permisos 0600 y el usuario del servicio.')
        key = serialization.load_ssh_private_key(stored.read(4097), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError('La llave SFTP debe ser Ed25519.')
    return path, key.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode('ascii')


def xas_save_sftp_config(policy, endpoint, key_path):
    """Guarda la configuración de descarga y fija la clave de host firmada por ADMIN."""
    project = policy['xas_product']
    host, port, host_key = endpoint['host'], endpoint['port'], endpoint['host_key']
    if (not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', project)
            or not re.fullmatch(r'[A-Za-z0-9.-]+', host)
            or type(port) is not int or not 1 <= port <= 65535
            or not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/=]{68}', host_key)):
        raise ValueError('Destino SFTP inválido.')
    folder = key_path.parent
    known_hosts = folder / (project + '.known_hosts')
    host_token = host if port == 22 else f'[{host}]:{port}'
    config = dict(project=project, sftp=f'{project}@{host}', sftp_port=port,
                  remote_root='/entregas', public_key=policy['xas_public_key'],
                  state_dir=str(folder / (project + '.updates')), identity_file=str(key_path),
                  known_hosts=str(known_hosts))
    for target, content in ((known_hosts, f'{host_token} {host_key}\n'),
                            (folder / (project + '.sftp.json'), json.dumps(config))):
        with tempfile.NamedTemporaryFile(dir=folder, delete=False, mode='w', encoding='ascii') as temp:
            try:
                temp.write(content)
                temp.flush()
                os.fsync(temp.fileno())
                os.replace(temp.name, target)
            finally:
                Path(temp.name).unlink(missing_ok=True)
