"""Sirve el depósito AS Shield con las autorizaciones vigentes de ADMIN."""
import argparse
import logging
import os
import re
import socket
import stat
import time
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

import paramiko
import psycopg2


PROJECT = re.compile(r'[a-z0-9][a-z0-9_-]{0,79}')
VERSION = r'[0-9]{8}_[0-9]{6}_[0-9]{6}_[a-f0-9]{8}'
LOGGER = logging.getLogger(__name__)


class LicenseAccess(paramiko.ServerInterface):
    """Autentica solo llaves registradas para un proyecto aprobado."""

    def __init__(self, authorize):
        """Prepara una sesión sin proyecto hasta que se apruebe la llave."""
        self.authorize = authorize
        self.project = self.public_key = None

    def get_allowed_auths(self, username):
        """Indica al cliente que se admite autenticación mediante llave SSH."""
        return 'publickey'

    def check_auth_publickey(self, username, key):
        """Usa el usuario SSH como código de proyecto y valida la llave en ADMIN."""
        if not PROJECT.fullmatch(username) or key.get_name() != 'ssh-ed25519':
            return paramiko.AUTH_FAILED
        public = f'{key.get_name()} {key.get_base64()}'
        if not self.authorize(username, public):
            return paramiko.AUTH_FAILED
        self.project, self.public_key = username, public
        return paramiko.AUTH_SUCCESSFUL

    def check_channel_request(self, kind, channel_id):
        """Acepta el canal del subsistema SFTP y rechaza canales de reenvío."""
        return paramiko.OPEN_SUCCEEDED if kind == 'session' else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED


class DeliveryFiles(paramiko.SFTPServerInterface):
    """Limita SFTP a la lectura de archivos publicados del proyecto de la sesión."""

    def __init__(self, server, root):
        """Fija el proyecto ya autenticado y el directorio raíz del depósito."""
        super().__init__(server)
        self.project = server.project
        self.root = root

    def _open_file(self, path):
        """Abre un archivo regular sin seguir enlaces en el directorio del proyecto."""
        # Traduce la ruta virtual a un archivo permitido dentro del proyecto autenticado.
        parts = path.split('/')
        if len(parts) != 4 or parts[:3] != ['', 'entregas', self.project]:
            raise PermissionError()
        filename = parts[-1]
        archive = rf'{re.escape(self.project)}_{VERSION}\.zip'
        if not re.fullmatch(rf'(latest\.json|{VERSION}\.json|{archive})', filename):
            raise PermissionError()
        # Abre ambos niveles sin seguir enlaces. El descriptor mantiene la referencia
        # al directorio durante toda la apertura del archivo.
        directory = os.open(self.project, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=self.root)
        try:
            descriptor = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                 dir_fd=directory)
        finally:
            os.close(directory)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            raise PermissionError()
        return os.fdopen(descriptor, 'rb')

    def open(self, path, flags, attr):
        """Entrega un lector SFTP para un ZIP o índice autorizado."""
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND | os.O_EXCL):
            return paramiko.SFTP_PERMISSION_DENIED
        try:
            handle = paramiko.SFTPHandle(flags)
            handle.readfile = self._open_file(path)
            return handle
        except PermissionError:
            return paramiko.SFTP_PERMISSION_DENIED
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)

    def stat(self, path):
        """Devuelve los metadatos del archivo bajo las mismas reglas que una descarga."""
        try:
            with self._open_file(path) as source:
                return paramiko.SFTPAttributes.from_stat(os.fstat(source.fileno()))
        except PermissionError:
            return paramiko.SFTP_PERMISSION_DENIED
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)

    lstat = stat


def approved(connection, project, public_key):
    """Consulta el estado de la instalación, la licencia y el proyecto en ADMIN."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT EXISTS (
                SELECT 1 FROM xas_sftp_authorized_keys
                WHERE project = %s AND public_key = %s
            )
        """, (project, public_key))
        return cursor.fetchone()[0]


def serve_session(connection, root, host_key, authorize):
    """Cierra la sesión si cambia la autorización o vence el tiempo máximo."""
    with paramiko.Transport(connection) as transport:
        transport.banner_timeout = 10
        transport.auth_timeout = 15
        # La llave de host identifica al servidor. La llave del cliente se comprueba aparte.
        transport.add_server_key(host_key)
        transport.set_subsystem_handler('sftp', paramiko.SFTPServer, DeliveryFiles, root=root)
        access = LicenseAccess(authorize)
        transport.start_server(server=access)
        channel = transport.accept(20)
        if channel is None:
            return
        # Reconsulta ADMIN durante la sesión para que una revocación corte la conexión.
        expires = time.monotonic() + 900
        while transport.is_active() and not channel.closed and time.monotonic() < expires:
            time.sleep(2)
            if not authorize(access.project, access.public_key):
                return


def main():
    """Configura el depósito y atiende un número acotado de conexiones SFTP."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--listen', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=2222)
    parser.add_argument('--root', required=True)
    parser.add_argument('--host-key', required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    host_key = paramiko.Ed25519Key.from_private_key_file(args.host_key)
    root = os.open(args.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)

    def authorize(project, public):
        """Lee la vista de autorizaciones con una cuenta de solo lectura."""
        try:
            with psycopg2.connect(connect_timeout=3) as database:
                database.set_session(readonly=True)
                try:
                    return approved(database, project, public)
                finally:
                    database.rollback()
        except psycopg2.Error:
            LOGGER.warning('No se pudo consultar la autorización SFTP en ADMIN.')
            return False
        finally:
            if 'database' in locals():
                database.close()

    slots = BoundedSemaphore(16)

    def run(connection):
        """Atiende una conexión y libera su cupo al finalizar."""
        try:
            with connection:
                serve_session(connection, root, host_key, authorize)
        except (OSError, EOFError, paramiko.SSHException):
            LOGGER.info('Terminó una negociación SFTP.')
        finally:
            slots.release()

    try:
        with socket.create_server((args.listen, args.port), backlog=32) as listener:
            with ThreadPoolExecutor(max_workers=16) as workers:
                while True:
                    connection, _ = listener.accept()
                    if slots.acquire(blocking=False):
                        workers.submit(run, connection)
                    else:
                        connection.close()
    finally:
        os.close(root)


if __name__ == '__main__':
    main()
