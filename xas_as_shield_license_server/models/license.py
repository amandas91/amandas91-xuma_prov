"""Licencias por base de datos: cupos y tolerancia sin conexión controlados en ADMIN."""

# El contrato define producto y cupos. Cada activación une la huella de una base
# con la identidad de su servidor. Una petición válida permite emitir un permiso
# firmado y, cuando procede, adjuntar datos de SFTP o una solicitud de respaldo.
from datetime import timezone
import hashlib
import ipaddress
import re
import json
import hmac
import secrets
import time
import uuid
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from ..delivery_crypto import xas_exchange_key, xas_module_key, xas_public_exchange, xas_seal
from ..protocol import xas_canonical, xas_b64, xas_unb64, xas_verify_installation

class XasLicenseContract(models.Model):
    _name = 'xas.as.shield.license.contract'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _rec_name = 'xas_name'
    _description = 'Licencia de software por base de datos'
    _order = 'xas_name'
    xas_name = fields.Char('Nombre de la licencia', required=True, help='Nombre interno para reconocer el contrato. Por ejemplo: Cliente ABC · Módulos MLA.', tracking=True)
    xas_partner_id = fields.Many2one('res.partner', string='Cliente', help='Persona o empresa a la que entregas los módulos protegidos.', tracking=True)
    # El UUID identifica el contrato al crearlo y permite buscarlo en ADMIN.
    # La credencial que prueba la posesión de la licencia se crea por separado.
    xas_license_id = fields.Char('Identificador de licencia', default=lambda self: str(uuid.uuid4()), readonly=True, copy=False, required=True, index=True, help='Código único de esta licencia. Cópialo en la configuración de AS Shield de la base cliente.')
    xas_project_id = fields.Many2one('xas.as.shield.project', string='Proyecto', ondelete='restrict', tracking=True)
    xas_product = fields.Char('Código de producto', default='mla', required=True, index=True, help='Debe coincidir con el producto del paquete protegido y de la configuración del cliente. Para MLA utiliza mla.', tracking=True)
    xas_enabled = fields.Boolean('Licencia habilitada', default=True, help='Permite emitir y renovar permisos para las instalaciones autorizadas. Desactivarla rechaza las próximas validaciones; un cliente sin conexión conserva el permiso hasta su vencimiento.', tracking=True)
    xas_max_databases = fields.Integer('Cupos de instalación', default=3, required=True, help='Máximo de instalaciones autorizadas al mismo tiempo. Cada copia aprobada ocupa un cupo. Un traslado reemplaza la instalación anterior de la misma base.', tracking=True)
    xas_max_offline_days = fields.Integer('Días sin conexión', default=7, required=True, help='Plazo máximo desde la última validación exitosa. Al vencer, se bloquean las funciones protegidas hasta validar otra vez. Los módulos pueden instalarse para preparar la base; el acceso permanece bloqueado hasta obtener autorización.', tracking=True)
    xas_allowed_modules = fields.Text('Módulos permitidos', default='*', help='Escribe * para incluir todos los módulos del producto. Para limitar el acceso, escribe nombres técnicos separados por comas, por ejemplo: xas_ventas, xas_reportes.', tracking=True)
    xas_activation_key = fields.Char('Clave de activación', readonly=True, copy=False, groups='base.group_system', help='Credencial privada para configurar el cliente junto con el identificador. El botón la copia sin mostrarla en pantalla. Si la renuevas, deberás actualizarla en todos los clientes de esta licencia.')
    xas_activation_key_hash = fields.Char(readonly=True, copy=False, groups='base.group_system')
    xas_public_key = fields.Char('Clave pública de verificación', compute='_xas_compute_public_key', help='Permite al cliente comprobar las firmas del servidor. Es pública y el generador la incorpora al paquete; normalmente no necesitas modificarla ni copiarla.')
    xas_activation_ids = fields.One2many('xas.as.shield.license.activation', 'xas_contract_id', string='Instalaciones')
    xas_blocked_module_ids = fields.One2many(
        'xas.as.shield.module.request', 'xas_contract_id', string='Módulos bloqueados')
    xas_last_request_at = fields.Datetime('Última solicitud', readonly=True, help='Momento de la última petición recibida con credenciales válidas. No significa que la licencia haya sido autorizada.')
    xas_status = fields.Selection([('active', 'Activa'), ('suspended', 'Suspendida')], string='Estado', compute='_xas_compute_overview')
    xas_used_count = fields.Integer('Cupos ocupados', compute='_xas_compute_overview')
    xas_available_count = fields.Integer('Cupos disponibles', compute='_xas_compute_overview')
    xas_unapproved_count = fields.Integer('Sin autorizar', compute='_xas_compute_overview')
    xas_legacy_count = fields.Integer('Clientes anteriores', compute='_xas_compute_overview')

    @api.depends('xas_enabled', 'xas_max_databases', 'xas_activation_ids.xas_enabled', 'xas_activation_ids.xas_installation_id')
    def _xas_compute_overview(self):
        """Resume el estado del contrato y los cupos utilizados, libres y pendientes."""
        # Cuenta las instalaciones autorizadas y distingue los clientes anteriores.
        for xas_record in self:
            xas_record.xas_status = 'active' if xas_record.xas_enabled else 'suspended'
            xas_record.xas_used_count = len(xas_record.xas_activation_ids.filtered('xas_enabled'))
            xas_record.xas_available_count = max(0, xas_record.xas_max_databases - xas_record.xas_used_count)
            xas_record.xas_unapproved_count = len(xas_record.xas_activation_ids.filtered(lambda xas_item: not xas_item.xas_enabled and xas_item.xas_installation_id != 'legacy'))
            xas_record.xas_legacy_count = len(xas_record.xas_activation_ids.filtered(lambda xas_item: xas_item.xas_installation_id == 'legacy'))

    _xas_license_id_unique = models.Constraint('UNIQUE(xas_license_id)', 'La licencia debe ser única.')

    @api.constrains('xas_max_databases', 'xas_max_offline_days', 'xas_product')
    def _xas_check_limits(self):
        """Comprueba el número de bases, los días sin conexión y el producto de la licencia."""
        # Rechaza cupos o plazos fuera del rango antes de guardar el contrato.
        for xas_record in self:
            if xas_record.xas_max_databases < 1 or not 1 <= xas_record.xas_max_offline_days <= 3650:
                raise ValidationError(_('Indica al menos una base y entre 1 y 3650 días sin conexión.'))
            if not xas_record.xas_product or len(xas_record.xas_product) > 100:
                raise ValidationError(_('El producto es obligatorio y admite hasta 100 caracteres.'))

    @api.onchange('xas_project_id')
    def _xas_onchange_project(self):
        """Copia el código del proyecto al seleccionar el proyecto en el formulario."""
        if self.xas_project_id:
            self.xas_product = self.xas_project_id.xas_code

    @api.constrains('xas_project_id', 'xas_product')
    def _xas_check_project_product(self):
        """Comprueba que la licencia y el proyecto usen el mismo código de producto."""
        for xas_record in self:
            if xas_record.xas_project_id and xas_record.xas_project_id.xas_code != xas_record.xas_product:
                raise ValidationError(_('El producto de la licencia debe coincidir con el proyecto.'))

    @api.model_create_multi
    def create(self, vals_list):
        """Asigna el producto y genera las credenciales iniciales de cada licencia."""
        # Cuando hay un proyecto, toma su código antes de generar la clave de activación.
        for vals in vals_list:
            xas_project = self.env['xas.as.shield.project'].browse(vals.get('xas_project_id'))
            if xas_project:
                vals['xas_product'] = xas_project.xas_code
            # Codifica 32 bytes aleatorios en una cadena apta para copiar. Guarda
            # la clave para entregarla al técnico, y su SHA-256 para comprobarla.
            xas_secret = secrets.token_urlsafe(32)
            vals.update(xas_activation_key=xas_secret, xas_activation_key_hash=hashlib.sha256(xas_secret.encode()).hexdigest())
        return super().create(vals_list)

    # Al rotar la clave se conserva el UUID. Cambian la credencial y su huella.
    def xas_action_rotate_key(self):
        """Genera otra clave de activación y actualiza la huella usada para validarla."""
        for xas_record in self:
            xas_secret = secrets.token_urlsafe(32)
            xas_record.write({'xas_activation_key': xas_secret, 'xas_activation_key_hash': hashlib.sha256(xas_secret.encode()).hexdigest()})
        return True

    # Esta clave Ed25519 pertenece a ADMIN. Las claves de activación pertenecen
    # a cada contrato. El cliente recibe la parte pública para verificar firmas.
    @api.model
    def _xas_signing_key(self):
        """Recupera o crea la clave privada Ed25519 del administrador."""
        # Recupera la clave de los parámetros de ADMIN y solo la genera si falta.
        xas_params = self.env['ir.config_parameter'].sudo()
        xas_key = xas_params.get_param('xas_as_shield.signing_private_key')
        if not xas_key:
            xas_private = Ed25519PrivateKey.generate()
            xas_key = xas_b64(xas_private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()))
            xas_params.set_param('xas_as_shield.signing_private_key', xas_key)
        return Ed25519PrivateKey.from_private_bytes(xas_unb64(xas_key))

    @api.model
    def _xas_public_key(self):
        """Obtiene y codifica la parte pública de la clave de firma."""
        return xas_b64(self._xas_signing_key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))

    def _xas_compute_public_key(self):
        """Muestra en cada licencia la clave pública del administrador."""
        xas_key = self._xas_public_key()
        for xas_record in self:
            xas_record.xas_public_key = xas_key

    @api.model
    def _xas_delivery_master(self, product, create=False):
        """Conserva una clave maestra estable por producto en el administrador."""
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', product):
            raise ValueError('Producto de entrega inválido')
        params = self.env['ir.config_parameter'].sudo()
        anchor = hashlib.sha256(product.encode()).hexdigest()
        name = 'xas_as_shield.delivery_master.' + anchor
        if create:
            # Evita que dos compilaciones iniciales generen claves diferentes.
            self.env.cr.execute('SELECT pg_advisory_xact_lock(%s)', (int.from_bytes(bytes.fromhex(anchor[:16]), 'big', signed=True),))
        value = params.get_param(name)
        if not value and create:
            value = secrets.token_hex(32)
            params.set_param(name, value)
        return bytes.fromhex(value) if value else None

    @api.model
    def _xas_issue(self, xas_data, xas_remote_ip=None):
        """Valida la solicitud, registra la instalación y firma la decisión de acceso."""
        # La petición incluye la huella de la base y el producto para acotar
        # el permiso. El nonce permite vincular la respuesta con esta consulta.
        xas_required = ('xas_license_id', 'xas_activation_key', 'xas_database_id', 'xas_product', 'xas_nonce')
        if not isinstance(xas_data, dict) or any((not isinstance(xas_data.get(xas_k), str) or not xas_data[xas_k] or len(xas_data[xas_k]) > 250 for xas_k in xas_required)):
            raise ValueError('Solicitud inválida')
        # Localiza el contrato y compara la huella de la clave de activación.
        xas_contract = self.search([('xas_license_id', '=', xas_data['xas_license_id'])], limit=1)
        if not xas_contract or not hmac.compare_digest(xas_contract.xas_activation_key_hash or '', hashlib.sha256(xas_data['xas_activation_key'].encode()).hexdigest()):
            raise PermissionError('Credenciales inválidas')
        self.env.cr.execute('SELECT id FROM xas_as_shield_license_contract WHERE id=%s FOR UPDATE', (xas_contract.id,))
        # Tras adquirir el bloqueo, vuelve a leer el estado vigente del contrato.
        xas_contract.invalidate_recordset()
        if xas_contract.xas_product != xas_data['xas_product']:
            raise PermissionError('Credenciales inválidas para el producto')
        xas_contract.xas_last_request_at = fields.Datetime.now()
        xas_now = int(time.time())
        xas_allow = xas_contract.xas_enabled and xas_contract.xas_product == xas_data['xas_product']
        xas_reason = 'ok' if xas_allow else 'license_disabled'
        XasActivation = self.env['xas.as.shield.license.activation']
        xas_v2 = xas_data.get('xas_version') == 2
        if not xas_v2:
            xas_allow, xas_reason = False, 'client_upgrade_required'
        else:
            # Comprueba que la solicitud venga de quien posee la identidad privada de esa instalación.
            xas_verify_installation(xas_data, xas_now)
            xas_activation = XasActivation.search([('xas_contract_id', '=', xas_contract.id), ('xas_database_id', '=', xas_data['xas_database_id']), ('xas_installation_id', '=', xas_data['xas_installation_id'])], limit=1)
            # Registra una instalación nueva como pendiente para que se autorice desde ADMIN.
            if not xas_activation:
                xas_activation = XasActivation.create({'xas_contract_id': xas_contract.id, 'xas_database_id': xas_data['xas_database_id'], 'xas_installation_id': xas_data['xas_installation_id']})
            # La ventana de solicitudes recientes impide aceptar mensajes repetidos.
            xas_nonces = json.loads(xas_activation.xas_nonces or '{}')
            xas_nonces = {xas_k: xas_v for xas_k, xas_v in xas_nonces.items() if xas_v >= xas_now - 610}
            if xas_data['xas_nonce'] in xas_nonces:
                raise ValueError('Solicitud repetida')
            xas_nonces[xas_data['xas_nonce']] = xas_now
            xas_values = {'xas_nonces': json.dumps(xas_nonces), 'xas_hostname': xas_data['xas_hostname'], 'xas_mac': xas_data['xas_mac'], 'xas_last_seen': fields.Datetime.now()}
            if xas_remote_ip:
                try:
                    xas_values['xas_ip'] = str(ipaddress.ip_address(xas_remote_ip))
                except ValueError:
                    pass
            xas_activation.write(xas_values)
            xas_sftp_key = xas_data.get('xas_sftp_public_key')
            if xas_sftp_key is not None:
                self.env['xas.as.shield.sftp.client']._xas_register_key(xas_activation, xas_sftp_key)
            if not xas_activation.xas_enabled:
                xas_allow, xas_reason = False, 'installation_pending_or_revoked'
        # Firma autorizaciones y rechazos para distinguir una revocación de una caída de red.
        xas_payload = {'xas_version': 1, 'xas_license_id': xas_contract.xas_license_id, 'xas_product': xas_data['xas_product'], 'xas_database_id': xas_data['xas_database_id'], 'xas_nonce': xas_data['xas_nonce'], 'xas_allow': bool(xas_allow), 'xas_reason': xas_reason, 'xas_issued_at': xas_now, 'xas_expires_at': xas_now + xas_contract.xas_max_offline_days * 86400, 'xas_refresh_after': xas_now + min(6 * 3600, xas_contract.xas_max_offline_days * 86400), 'xas_modules': [xas_part.strip() for xas_part in (xas_contract.xas_allowed_modules or '').split(',') if xas_part.strip()]}
        if xas_v2:
            xas_payload.update(xas_version=2, xas_installation_id=xas_data['xas_installation_id'])
        if xas_v2 and xas_allow and xas_data.get('xas_day_zero_poll') is True:
            # La renovación firmada identifica la misma base y la misma instalación.
            pending = xas_activation._xas_pending_backup()
            if pending:
                xas_payload['xas_day_zero_request'] = {
                    'id': pending,
                    'recipient': xas_public_exchange(xas_exchange_key(self._xas_signing_key())),
                    'expires': int(xas_activation.xas_day_zero_deadline.replace(tzinfo=timezone.utc).timestamp()),
                }
        if xas_v2 and xas_allow and xas_sftp_key:
            configuration = xas_contract._xas_sftp_endpoint()
            if configuration:
                xas_payload['xas_sftp'] = configuration
        module = xas_data.get('xas_delivery_module')
        requested = xas_data.get('xas_requested_module', module)
        if requested is not None:
            if not xas_v2 or not isinstance(requested, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}', requested):
                raise ValueError('Módulo solicitado inválido')
            if module is not None and module != requested:
                raise ValueError('El módulo solicitado no coincide con el módulo de entrega')
            if xas_allow and '*' not in xas_payload['xas_modules'] and requested not in xas_payload['xas_modules']:
                xas_contract._xas_report_blocked_module(requested)
        if module is not None:
            if not xas_v2 or not isinstance(module, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}', module):
                raise ValueError('Módulo de entrega inválido')
            if xas_allow and ('*' in xas_payload['xas_modules'] or module in xas_payload['xas_modules']):
                master = self._xas_delivery_master(xas_payload['xas_product'])
                if master:
                    # Solo una instalación aprobada recibe una clave y solo del módulo autorizado.
                    context = xas_canonical([xas_payload['xas_product'], module, xas_payload['xas_installation_id'], xas_payload['xas_nonce']])
                    xas_payload['xas_delivery_key'] = xas_seal(
                        X25519PrivateKey.generate(), xas_data.get('xas_exchange_key'), context,
                        xas_module_key(master, xas_payload['xas_product'], module))
        # Firma el contenido completo con una representación JSON determinista.
        # El cliente recibe la decisión, su vigencia y los módulos autorizados.
        return {'xas_payload': xas_payload, 'xas_signature': xas_b64(self._xas_signing_key().sign(xas_canonical(xas_payload)))}

    def _xas_sftp_endpoint(self):
        """Obtiene la dirección y la clave de host que ADMIN firma para el cliente."""
        self.ensure_one()
        project = self.xas_project_id
        if not project or not project.active:
            return False
        params = self.env['ir.config_parameter'].sudo()
        host = params.get_param('xas_as_shield.sftp_host')
        key = params.get_param('xas_as_shield.sftp_host_key')
        port = params.get_param('xas_as_shield.sftp_port', '2222')
        if (not host or not re.fullmatch(r'[A-Za-z0-9.-]+', host) or not key
                or not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/=]{68}', key)
                or not port.isascii() or not port.isdecimal() or len(port) > 5
                or not 1 <= int(port) <= 65535):
            return False
        return {'host': host, 'port': int(port), 'host_key': key}

    def _xas_report_blocked_module(self, module):
        """Registra una sola alerta pendiente por módulo bajo el bloqueo del contrato."""
        self.ensure_one()
        requests = self.env['xas.as.shield.module.request']
        domain = [('xas_contract_id', '=', self.id), ('xas_module', '=', module)]
        if requests.search_count(domain):
            return
        # Limita la cantidad de avisos que una instalación puede dejar pendientes.
        if requests.search_count([('xas_contract_id', '=', self.id)], limit=100) >= 100:
            return
        requests.create({'xas_contract_id': self.id, 'xas_module': module})
        self.message_post(body=_('Se bloqueó el módulo %s. Revisa la pestaña Módulos bloqueados.', module),
                          subtype_xmlid='mail.mt_note')


class XasModuleRequest(models.Model):
    _name = 'xas.as.shield.module.request'
    _description = 'Módulo bloqueado por licencia'
    _rec_name = 'xas_module'

    xas_contract_id = fields.Many2one(
        'xas.as.shield.license.contract', required=True, ondelete='cascade', index=True)
    xas_module = fields.Char('Módulo técnico', required=True)
    _xas_unique_module = models.Constraint(
        'UNIQUE(xas_contract_id, xas_module)', 'El módulo ya tiene un aviso pendiente.')

    def xas_action_allow_module(self):
        """Agrega solo el módulo seleccionado tras la confirmación del administrador."""
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Solo un administrador puede autorizar módulos.'))
        self.check_access('read')
        contract = self.xas_contract_id
        self.env.cr.execute('SELECT id FROM xas_as_shield_license_contract WHERE id=%s FOR UPDATE', (contract.id,))
        if not self.exists():
            return
        contract.invalidate_recordset(['xas_allowed_modules'])
        module = self.xas_module
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}', module):
            raise ValidationError(_('El nombre técnico del módulo no es válido.'))
        allowed = [item.strip() for item in (contract.xas_allowed_modules or '').split(',') if item.strip()]
        if '*' not in allowed and module not in allowed:
            contract.xas_allowed_modules = ', '.join([*allowed, module])
        self.sudo().unlink()
        return {'type': 'ir.actions.client', 'tag': 'reload'}


class XasActivation(models.Model):
    _name = 'xas.as.shield.license.activation'
    _rec_name = 'xas_database_id'
    _description = 'Base de datos autorizada'
    xas_contract_id = fields.Many2one('xas.as.shield.license.contract', string='Licencia', required=True, ondelete='cascade', index=True, help='Contrato que define el producto, los cupos y el plazo sin conexión de esta instalación.')
    xas_database_id = fields.Char('Identificador de base', required=True, index=True, help='Huella del UUID y nombre de la base. Dos servidores con el mismo respaldo pueden compartir esta huella y tener instalaciones distintas.')
    xas_enabled = fields.Boolean('Ocupa un cupo', default=False, help='Indica que esta instalación tiene aprobación registrada. El contrato también debe estar habilitado. Los registros anteriores conservan su cupo hasta revocarlos o trasladarlos, pero necesitan actualizar el cliente.')
    xas_last_seen = fields.Datetime('Último contacto', readonly=True, help='Última solicitud firmada de esta instalación, autorizada o rechazada. En registros antiguos conserva la fecha registrada por el cliente anterior.')
    xas_installation_id = fields.Char('Identificador de instalación', required=True, default='legacy', readonly=True, index=True, help='Identidad del servidor vinculada a una clave fuera de PostgreSQL. legacy indica un registro anterior: actualiza el validador y pulsa Validar ahora desde el cliente.')
    xas_hostname = fields.Char('Nombre del servidor', readonly=True, help='Nombre informado por la instalación cliente. Sirve para reconocerla; no sustituye su identidad firmada.')
    xas_ip = fields.Char('Última IP observada', readonly=True, help='Dirección observada por el servicio al recibir la petición. Puede corresponder a un proxy o una salida compartida. Cambiar de IP no revoca la licencia.')
    xas_mac = fields.Char('MAC informada', readonly=True, help='Dato de diagnóstico enviado por el cliente. Puede cambiar o no estar disponible; no se utiliza como prueba única de identidad.')
    xas_day_zero_origin = fields.Char('URL del Odoo cliente', groups='base.group_system',
                                     help='Origen HTTPS del cliente. Para pruebas locales usa http://localhost con su puerto.')
    xas_day_zero_database = fields.Char('Nombre de la base cliente', groups='base.group_system',
                                       help='Nombre exacto de PostgreSQL que Odoo usa para seleccionar la base.')

    xas_day_zero_request = fields.Char(readonly=True, copy=False)
    xas_day_zero_deadline = fields.Datetime(readonly=True, copy=False)

    xas_day_zero_received_request = fields.Char(readonly=True, copy=False)
    xas_day_zero_digest = fields.Char(readonly=True, copy=False)
    xas_day_zero_received = fields.Datetime(readonly=True, copy=False)
    xas_day_zero_backup = fields.Binary(attachment=True, readonly=True, copy=False, groups='base.group_system')

    def xas_action_download_backup(self):
        """Abre el adjunto verificado para un administrador de soporte."""
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Se requiere acceso de administrador.'))
        if not self.xas_day_zero_received:
            raise ValidationError(_('Aún no se ha recibido un respaldo verificado.'))
        return {'type': 'ir.actions.act_url', 'target': 'download',
                'url': f'/web/content/{self._name}/{self.id}/xas_day_zero_backup/AS-Shield-Dia-0.zip?download=true'}

    def _xas_pending_backup(self):
        """Obtiene una solicitud de respaldo vigente a partir del permiso disponible."""
        self.ensure_one()
        if (self.xas_day_zero_received_request != self.xas_day_zero_request
                and self.xas_day_zero_deadline and self.xas_day_zero_deadline > fields.Datetime.now()):
            return self.xas_day_zero_request or False
        return False

    def xas_action_request_backup(self):
        """Deja una solicitud en espera de la siguiente consulta del cliente."""
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Se requiere acceso de administrador.'))
        self.check_access('write')
        if not self.xas_enabled or not self.xas_contract_id.xas_enabled or self.xas_installation_id == 'legacy':
            raise ValidationError(_('Selecciona una instalación autorizada.'))
        self.env.cr.execute(
            'SELECT id FROM xas_as_shield_license_activation WHERE id = %s FOR UPDATE', (self.id,))
        self.invalidate_recordset(['xas_day_zero_request', 'xas_day_zero_deadline'])
        if not self._xas_pending_backup():
            self.write({'xas_day_zero_request': secrets.token_hex(16),
                        'xas_day_zero_deadline': fields.Datetime.add(fields.Datetime.now(), hours=24)})
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'type': 'info', 'title': _('Solicitud de respaldo de Día 0'),
                           'message': _('Se entregará en la próxima consulta de la instalación.')}}

    def xas_action_day_zero(self):
        """Abre el asistente autenticado en el cliente identificado por esta fila."""
        from urllib.parse import urlencode, urlsplit
        from odoo.exceptions import AccessError, UserError

        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Día 0 requiere acceso de administrador.')
        url = urlsplit(self.xas_day_zero_origin or '')
        local = url.hostname in ('localhost', '127.0.0.1', '::1')
        if (not url.hostname or url.username is not None or url.password is not None
                or url.path not in ('', '/') or url.query or url.fragment
                or (url.scheme != 'https' and not (local and url.scheme == 'http'))
                or not self.xas_day_zero_database or self.xas_installation_id == 'legacy'):
            raise UserError('Abre el detalle de la instalación y configura la URL y el nombre exacto de la base cliente.')
        if not self.xas_enabled or not self.xas_contract_id.xas_enabled:
            raise UserError(_('Día 0 requiere una instalación autorizada.'))
        payload = dict(operation='day-zero', database=self.xas_day_zero_database,
                       database_id=self.xas_database_id, installation_id=self.xas_installation_id,
                       license_id=self.xas_contract_id.xas_license_id,
                       product=self.xas_contract_id.xas_product, expires=int(time.time()) + 300,
                       nonce=secrets.token_hex(16))
        message = xas_canonical(payload)
        signature = self.xas_contract_id._xas_signing_key().sign(message)
        query = urlencode(dict(db=self.xas_day_zero_database, ticket=xas_b64(message),
                               signature=xas_b64(signature)))
        return {'type': 'ir.actions.act_url', 'target': 'new',
                'url': url.geturl().rstrip('/') + '/xas-shield/day-zero?' + query}

    xas_nonces = fields.Text(readonly=True, groups='base.group_system', copy=False)
    xas_display_name = fields.Char('Instalación', compute='_xas_compute_presentation')
    xas_status = fields.Selection([('legacy', 'Actualizar cliente'), ('authorized', 'Autorizada'), ('blocked', 'Sin autorización'), ('suspended', 'Licencia suspendida')], string='Estado', compute='_xas_compute_presentation')

    @api.depends('xas_hostname', 'xas_installation_id', 'xas_enabled', 'xas_contract_id.xas_enabled')
    def _xas_compute_presentation(self):
        """Calcula el nombre y el estado visibles de una instalación."""
        for xas_record in self:
            xas_legacy = xas_record.xas_installation_id == 'legacy'
            xas_record.xas_display_name = ('Cliente anterior' if xas_legacy else xas_record.xas_hostname or 'Servidor sin nombre')
            xas_record.xas_status = ('legacy' if xas_legacy else 'suspended' if not xas_record.xas_contract_id.xas_enabled else 'authorized' if xas_record.xas_enabled else 'blocked')

    _xas_database_unique = models.Constraint('UNIQUE(xas_contract_id, xas_database_id, xas_installation_id)', 'Esta instalación ya está registrada.')

    @api.constrains('xas_enabled', 'xas_contract_id', 'xas_installation_id')
    def _xas_check_approval(self):
        """Comprueba que la instalación tenga identidad actual y cupo disponible."""
        # Solo evalúa el cupo para instalaciones que pasarán a estar autorizadas.
        for xas_record in self:
            if not xas_record.xas_enabled:
                continue
            xas_contract = xas_record.xas_contract_id
            self.env.cr.execute('SELECT id FROM xas_as_shield_license_contract WHERE id=%s FOR UPDATE', (xas_contract.id,))
            xas_contract.xas_last_request_at = fields.Datetime.now()
            if xas_record.xas_installation_id == 'legacy':
                raise ValidationError(_('Actualiza el cliente y registra su identidad antes de autorizar.'))
            if self.search_count([('xas_contract_id', '=', xas_contract.id), ('xas_enabled', '=', True)]) > xas_contract.xas_max_databases:
                raise ValidationError(_('No hay cupos disponibles. Autoriza un traslado o aumenta las bases permitidas.'))

    def xas_action_approve(self):
        """Autoriza la instalación para que pueda recibir permisos al validar."""
        self.write({'xas_enabled': True})
        return True

    def xas_action_transfer(self):
        """Traslada el cupo a esta instalación y revoca las otras de la misma base."""
        self.ensure_one()
        self.env.cr.execute('SELECT id FROM xas_as_shield_license_contract WHERE id=%s FOR UPDATE', (self.xas_contract_id.id,))
        self.search([('xas_contract_id', '=', self.xas_contract_id.id), ('xas_database_id', '=', self.xas_database_id), ('id', '!=', self.id), ('xas_enabled', '=', True)]).write({'xas_enabled': False})
        return self.xas_action_approve()

    def xas_action_revoke(self):
        """Retira la autorización de la instalación y libera su cupo."""
        self.write({'xas_enabled': False})
        return True
