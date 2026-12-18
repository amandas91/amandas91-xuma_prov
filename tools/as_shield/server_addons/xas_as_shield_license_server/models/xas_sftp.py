"""Registros operativos de acceso y consulta del depósito de entregas."""

# Relaciona las instalaciones con sus llaves públicas SFTP y presenta el depósito
# de entregas a soporte. Los registros permiten revisar rutas, versiones y contenido.
import hashlib
import re
from zipfile import BadZipFile, ZipFile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class XasSftpContract(models.Model):
    _inherit = 'xas.as.shield.license.contract'

    xas_sftp_client_ids = fields.One2many(
        'xas.as.shield.sftp.client', 'xas_contract_id', string='Clientes SFTP')
    xas_sftp_authorized_count = fields.Integer('Máquinas autorizadas', compute='_xas_compute_sftp_counts')
    xas_sftp_using_count = fields.Integer('Con descarga SFTP confirmada', compute='_xas_compute_sftp_counts')

    @api.depends('xas_enabled', 'xas_activation_ids.xas_enabled',
                 'xas_activation_ids.xas_installation_id', 'xas_sftp_client_ids.active',
                 'xas_sftp_client_ids.xas_state', 'xas_sftp_client_ids.xas_last_download',
                 'xas_sftp_client_ids.xas_last_version', 'xas_sftp_client_ids.xas_activation_id')
    def _xas_compute_sftp_counts(self):
        """Cuenta cada máquina autorizada una vez, aunque tenga varias bases o proyectos."""
        for contract in self:
            authorized = contract.xas_activation_ids.filtered(
                lambda activation: contract.xas_enabled and activation.xas_enabled
                and activation.xas_installation_id != 'legacy')
            downloads = contract.xas_sftp_client_ids.filtered(
                lambda client: client.xas_state == 'enabled' and client.xas_activation_id in authorized
                and client.xas_last_version and client.xas_last_download)
            contract.xas_sftp_authorized_count = len(set(authorized.mapped('xas_installation_id')))
            contract.xas_sftp_using_count = len(set(downloads.mapped('xas_activation_id.xas_installation_id')))

    def xas_action_manage_sftp_clients(self):
        """Abre los registros SFTP limitados a las instalaciones de esta licencia."""
        self.ensure_one()
        self.check_access('read')
        action = self.env['ir.actions.actions']._for_xml_id(
            'xas_as_shield_license_server.xas_action_sftp_clients')
        action['domain'] = [('xas_contract_id', '=', self.id)]
        action['context'] = {'xas_sftp_contract_id': self.id}
        return action


class XasSftpClient(models.Model):
    _name = 'xas.as.shield.sftp.client'
    _description = 'Cliente de entregas SFTP'
    _rec_name = 'xas_activation_id'

    xas_activation_id = fields.Many2one(
        'xas.as.shield.license.activation', string='Instalación', required=True, ondelete='restrict')
    xas_project_id = fields.Many2one(
        'xas.as.shield.project', string='Proyecto', required=True, ondelete='restrict')
    xas_contract_id = fields.Many2one(related='xas_activation_id.xas_contract_id', string='Licencia', store=True)
    xas_hostname = fields.Char(related='xas_activation_id.xas_hostname', string='Servidor cliente')
    xas_license_state = fields.Selection(related='xas_activation_id.xas_status', string='Estado de licencia')
    xas_user = fields.Char('Cuenta SFTP')
    xas_fingerprint = fields.Char('Huella de llave pública')
    xas_public_key = fields.Char('Llave pública SSH', readonly=True, copy=False)

    @api.model
    def _xas_register_key(self, activation, public_key):
        """Registra la llave pública de una instalación que ya firmó su solicitud."""
        if not isinstance(public_key, str) or not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/=]{68}', public_key):
            raise ValueError('Llave pública SFTP inválida')
        key = serialization.load_ssh_public_key(public_key.encode('ascii'))
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError('La llave pública SFTP debe ser Ed25519')
        project = activation.xas_contract_id.xas_project_id
        if not project:
            return
        domain = [('xas_activation_id', '=', activation.id), ('xas_project_id', '=', project.id)]
        client = self.with_context(active_test=False).search(domain, limit=1)
        values = {
            'xas_public_key': public_key,
            'xas_fingerprint': hashlib.sha256(key.public_bytes_raw()).hexdigest(),
        }
        if client:
            if client.xas_public_key != public_key:
                # Cambiar la llave devuelve la ficha al estado pendiente de aprovisionar.
                client.write(dict(values, xas_state='pending'))
        else:
            self.create(dict(values, xas_activation_id=activation.id, xas_project_id=project.id))

    xas_state = fields.Selection(
        [('pending', 'Pendiente'), ('enabled', 'Habilitado'), ('revoked', 'Revocado')],
        string='Acceso registrado', default='pending', required=True,
        help='Estado registrado por el administrador. Refleja el seguimiento del aprovisionamiento SSH.')
    xas_last_version = fields.Char(
        'Última descarga confirmada', help='Versión comprobada mediante evidencia de descarga.')
    xas_last_download = fields.Datetime('Fecha de descarga confirmada')
    xas_request_state = fields.Selection(
        [('pending', 'Solicitado'), ('preparing', 'En preparación'), ('done', 'Publicado')],
        string='Solicitud de empaquetado')
    xas_request = fields.Text('Detalle de la solicitud')
    active = fields.Boolean(default=True)

    _xas_unique_installation = models.Constraint(
        'UNIQUE(xas_activation_id, xas_project_id)', 'Ya existe un registro para esta instalación y proyecto.')


class XasSftpInventory(models.TransientModel):
    _name = 'xas.as.shield.sftp.inventory'
    _description = 'Historial de entregas SFTP'

    def _compute_display_name(self):
        """Usa un título legible para el inventario y su ruta de navegación."""
        for inventory in self:
            inventory.display_name = _('Historial de entregas SFTP')

    xas_line_ids = fields.Many2many('xas.as.shield.sftp.file', string='Entregas')

    @api.model
    def xas_action_open(self):
        """Abre un inventario nuevo para el administrador actual."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Solo los administradores pueden consultar el depósito.'))
        inventory = self.create({})
        return inventory.xas_action_refresh()

    def xas_action_refresh(self):
        """Lee los ZIP de las carpetas de proyectos y reemplaza la consulta anterior."""
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Solo los administradores pueden consultar el depósito.'))
        self.check_access('write')
        setting = self.env['ir.config_parameter'].sudo().get_param('xas_as_shield.release_root')
        root = Path(setting or '')
        if not root.is_absolute() or not root.is_dir():
            raise UserError(_('Configura un depósito SFTP existente antes de consultar sus entregas.'))
        from ..xas_generator.as_shield.releases import PRODUCT, VERSION

        public = self.env['xas.as.shield.license.contract']._xas_public_key()
        lines = []
        try:
            for directory in sorted(root.iterdir()):
                if directory.is_symlink() or not directory.is_dir() or not PRODUCT.fullmatch(directory.name):
                    continue
                latest = self._xas_read_index(directory / 'latest.json', directory.name, public)
                for package in sorted(directory.glob('*.zip')):
                    if package.is_symlink() or not package.is_file():
                        continue
                    info = package.stat()
                    version = package.stem.removeprefix(directory.name + '_')
                    archived = self._xas_read_index(directory / (version + '.json'), directory.name, public) if (
                        package.stem.startswith(directory.name + '_') and VERSION.fullmatch(version)
                    ) else {}
                    index = latest if latest.get('file') == package.name else archived
                    if index.get('file') != package.name or index.get('size') != info.st_size:
                        index = {}
                    lines.append({
                        'xas_project': directory.name,
                        'xas_filename': package.name,
                        'xas_version': index.get('version'),
                        'xas_size': info.st_size,
                        'xas_modified': datetime.fromtimestamp(info.st_mtime, timezone.utc).replace(tzinfo=None),
                        'xas_current': bool(index and latest.get('file') == package.name),
                        'xas_signed_index': bool(index),
                    })
        except OSError as error:
            raise UserError(_('No se pudo leer el depósito SFTP. Revisa los permisos del servicio Odoo.')) from error
        # Conserva la ficha y su conversación al volver a leer el mismo archivo.
        self.env.cr.execute("SELECT pg_advisory_xact_lock(hashtext('xas.as.shield.sftp.inventory'))")
        files = self.env['xas.as.shield.sftp.file'].sudo()
        existing = {(row.xas_project, row.xas_filename): row for row in files.search([])}
        visible = []
        for values in lines:
            entry = existing.get((values['xas_project'], values['xas_filename']))
            if entry:
                changed = {key: value for key, value in values.items() if entry[key] != value}
                if changed:
                    entry.write(changed)
            else:
                entry = files.create(values)
            visible.append(entry.id)
        self.write({'xas_line_ids': [fields.Command.set(visible)]})
        return {
            'type': 'ir.actions.act_window',
            'name': _('Historial de entregas SFTP'),
            # Usa las fichas persistentes para habilitar búsqueda y agrupación.
            # El dominio conserva el alcance del escaneo, incluso si se retiró un ZIP.
            'res_model': files._name,
            'view_mode': 'list,form',
            'views': [
                (self.env.ref('xas_as_shield_license_server.xas_view_sftp_file_list').id, 'list'),
                (self.env.ref('xas_as_shield_license_server.xas_view_sftp_file_form').id, 'form'),
            ],
            'search_view_id': (self.env.ref('xas_as_shield_license_server.xas_view_sftp_file_search').id,
                               _('Buscar entregas SFTP')),
            'domain': [('id', 'in', visible)],
            'target': 'current',
        }

    @api.model
    def _xas_read_index(self, path, project, public_key):
        """Devuelve los datos del índice si la firma y el proyecto son válidos."""
        from ..xas_generator.as_shield.releases import verify_manifest

        if path.is_symlink() or not path.is_file():
            return {}
        try:
            with path.open('rb') as stream:
                contents = stream.read(65537)
            return verify_manifest(contents, project, public_key) if len(contents) <= 65536 else {}
        except (ValueError, OSError):
            return {}


class XasSftpFile(models.Model):
    _name = 'xas.as.shield.sftp.file'
    _description = 'Entrega SFTP'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _mail_post_access = 'read'
    _rec_name = 'xas_filename'
    _order = 'xas_project, xas_modified desc'

    xas_project = fields.Char('Proyecto', required=True,
        help='Identifica el proyecto al que pertenece este paquete. Los clientes autorizados para ese proyecto consultan su carpeta SFTP.')
    xas_filename = fields.Char('Archivo ZIP', required=True,
        help='Se forma con el código del proyecto, un guion bajo, la versión de entrega y .zip. Ejemplo: shield_qa_20261125_232947_150183_ba705599.zip.')
    xas_version = fields.Char('Versión de entrega',
        help='Se genera al publicar con la fecha y hora UTC, seis dígitos de microsegundos y los primeros ocho caracteres hexadecimales de un UUID aleatorio. En 20261125_232947_150183_ba705599, es el 25 de noviembre de 2026 a las 23:29:47 UTC, con 150183 microsegundos y el sufijo ba705599.')
    xas_size = fields.Integer('Tamaño en bytes',
        help='Indica cuántos bytes ocupa el ZIP. El cliente compara este valor con el índice firmado antes de usar la descarga.')
    xas_modified = fields.Datetime('Fecha del archivo',
        help='Fecha en que se modificó por última vez el ZIP del servidor. Odoo la muestra en tu zona horaria.')
    xas_current = fields.Boolean('Entrega vigente', tracking=True,
        help='Indica que el índice latest.json del proyecto apunta a esta entrega.')
    xas_signed_index = fields.Boolean('Índice firmado', tracking=True,
        help='Indica que el inventario verificó la firma del índice y que el tamaño del ZIP coincide con lo declarado.')

    xas_server_path = fields.Char('ZIP en el servidor', compute='_xas_compute_paths',
        help='Ubicación del ZIP en el disco del servidor de ADMIN. Cópiala si necesitas localizar el archivo desde una sesión en ese servidor.')
    xas_sftp_path = fields.Char('ZIP por SFTP', compute='_xas_compute_paths',
        help='Ruta que ve el cliente al conectarse por SFTP. Cópiala si necesitas consultar o descargar el ZIP con un cliente SFTP autorizado.')
    xas_version_index_path = fields.Char('Índice de esta versión', compute='_xas_compute_paths',
        help='El índice se llama como la versión de entrega seguida de .json y se guarda en la carpeta del proyecto. El cliente lo usa para comprobar esta entrega concreta mediante el nombre del ZIP, su tamaño y su huella SHA-256.')
    xas_latest_index_path = fields.Char('Índice vigente', compute='_xas_compute_paths',
        help='El nombre latest.json es fijo. Al publicar, se actualiza con el índice firmado de la nueva entrega para que el cliente sepa qué ZIP descargar.')

    xas_zip_sha256 = fields.Char('SHA-256 del ZIP', compute='_xas_compute_integrity',
        help='Huella del archivo ZIP completo guardada en el índice firmado.')
    xas_zip_md5 = fields.Char('MD5 del ZIP', compute='_xas_compute_integrity',
        help='Huella adicional del ZIP completo. Las entregas anteriores pueden no tenerla.')
    xas_module_signatures = fields.Text('Firmas de los módulos', compute='_xas_compute_integrity',
        help='Compara cada valor con el campo signature de xas_integrity.json dentro del módulo correspondiente.')

    @api.depends('xas_version_index_path', 'xas_project', 'xas_filename')
    def _xas_compute_integrity(self):
        # La ficha muestra cifras autenticadas por ADMIN, incluso si el ZIP
        # se alteró después de publicar. Nunca las recalcula del ZIP actual.
        public_key = self.env['xas.as.shield.license.contract']._xas_public_key()
        reader = self.env['xas.as.shield.sftp.inventory']
        for entry in self:
            path = entry.xas_version_index_path
            manifest = reader._xas_read_index(Path(path), entry.xas_project, public_key) if path else {}
            if manifest.get('file') != entry.xas_filename:
                manifest = {}
            entry.xas_zip_sha256 = manifest.get('sha256')
            entry.xas_zip_md5 = manifest.get('md5')
            entry.xas_module_signatures = '\n'.join(
                f'{name}  {signature}' for name, signature in
                sorted(manifest.get('module_signatures', {}).items()))

    xas_zip_folders = fields.Text('Carpetas del ZIP', compute='_xas_compute_zip_contents',
        help='Muestra las carpetas y subcarpetas dentro del ZIP. Sirve para revisar cómo quedó organizado el paquete publicado.')

    xas_zip_modules = fields.Text('Módulos', compute='_xas_compute_zip_contents',
        help='Identifica cada módulo de Odoo por su nombre técnico. Incluye el validador de licencias y permite comprobar qué módulos se empacaron.')

    @api.depends('xas_server_path')
    def _xas_compute_zip_contents(self):
        # La tabla de entradas permite listar carpetas sin descomprimir archivos.
        """Lee las entradas del ZIP y presenta sus carpetas y módulos en la ficha."""
        from ..xas_generator.as_shield.releases import MAX_ZIP

        for entry in self:
            entry.xas_zip_folders = _('El ZIP no está disponible o no se pudo leer.')
            entry.xas_zip_modules = entry.xas_zip_folders
            if not entry.xas_server_path:
                continue
            path = Path(entry.xas_server_path)
            try:
                if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
                    continue
                if path.stat().st_size > MAX_ZIP:
                    continue
                folders = set()
                modules = set()
                with ZipFile(path) as archive:
                    for member in archive.infolist():
                        relative = PurePosixPath(member.filename)
                        if relative.is_absolute() or '..' in relative.parts or '\\' in member.filename:
                            continue
                        if member.is_dir() and relative.parts:
                            folders.add(relative.as_posix())
                        folders.update(parent.as_posix() for parent in relative.parents if parent.parts)
                        # Los módulos publicados tienen el manifiesto en su carpeta raíz.
                        if (not member.is_dir() and len(relative.parts) == 2
                                and relative.name == '__manifest__.py'):
                            modules.add(relative.parts[0])
                entry.xas_zip_folders = '\n'.join(sorted(folders)) or _('El ZIP no contiene carpetas.')
                entry.xas_zip_modules = '\n'.join(sorted(modules)) or _('El ZIP no contiene módulos de Odoo.')
            except (BadZipFile, OSError, UnicodeError):
                continue

    @api.depends('xas_project', 'xas_filename', 'xas_version', 'xas_current', 'xas_signed_index')
    def _xas_compute_paths(self):
        """Muestra rutas del depósito configurado y la ubicación virtual del ZIP."""
        from ..xas_generator.as_shield.releases import PRODUCT, VERSION

        root = Path(self.env['ir.config_parameter'].sudo().get_param('xas_as_shield.release_root') or '')
        for entry in self:
            project, filename = entry.xas_project or '', entry.xas_filename or ''
            valid = bool(PRODUCT.fullmatch(project) and filename and filename == Path(filename).name
                         and filename.endswith('.zip'))
            folder = root / project if valid and root.is_absolute() else None
            entry.xas_server_path = str(folder / filename) if folder else False
            entry.xas_sftp_path = f'/entregas/{project}/{filename}' if valid and entry.xas_signed_index else False
            entry.xas_version_index_path = (
                str(folder / (entry.xas_version + '.json'))
                if folder and VERSION.fullmatch(entry.xas_version or '') else False)
            entry.xas_latest_index_path = str(folder / 'latest.json') if folder and entry.xas_current else False

    _xas_unique_file = models.Constraint(
        'UNIQUE(xas_project, xas_filename)', 'Ya existe una ficha para este archivo.')

    def xas_action_download_zip(self):
        """Abre la descarga HTTP de la entrega usando la sesión de ADMIN."""
        self.ensure_one()
        self.check_access('read')
        if self.env.cr.dbname != 'ADMIN_TU_ERP' or not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Solo los administradores de ADMIN pueden descargar la entrega.'))
        return {'type': 'ir.actions.act_url', 'target': 'download',
                'url': f'/xas-as-shield/admin/deliveries/{self.id}/zip'}

    def xas_action_open_delivery(self):
        """Abre la ficha persistente de la entrega con su conversación."""
        self.ensure_one()
        self.check_access('read')
        return {
            'type': 'ir.actions.act_window',
            'name': _('Entrega SFTP'),
            'res_model': self._name,
            'res_id': self.id,
            'views': [(self.env.ref('xas_as_shield_license_server.xas_view_sftp_file_form').id, 'form')],
            'target': 'current',
        }
