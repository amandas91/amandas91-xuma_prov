# Gestiona los permisos firmados por base, la renovación frente a ADMIN y el
# estado de las entregas. El cron encola el trabajo y el proceso externo lo realiza.

import zipfile
import subprocess
"""Permisos por base: instalación en línea y tolerancia firmada durante desconexiones."""
import hashlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urlsplit
import requests
from odoo import api, fields, models, SUPERUSER_ID, _
from odoo.exceptions import UserError
from ..protocol import xas_verify, xas_authorize_cached, XasLeaseError, xas_b64, xas_canonical
from ..delivery_crypto import xas_exchange_key, xas_public_exchange
from ..identity import _xas_identity_path, xas_identity, xas_load_installation_secret, xas_sftp_identity, xas_save_sftp_config

def xas_catalog():
    """Lee las políticas públicas de los productos incluidos en el paquete cliente."""
    xas_path = Path(__file__).resolve().parents[1] / 'xas_catalog.json'
    return json.loads(xas_path.read_text()) if xas_path.exists() else {}

class XasLicenseClient(models.Model):
    _name = 'xas.as.shield.license.client'
    _rec_name = 'xas_product'
    _description = 'Odoo Core'
    xas_product = fields.Char('Producto', required=True, default='mla', help='Código del producto indicado por soporte. Identifica qué módulos y entregas corresponden a esta licencia.')
    xas_license_id = fields.Char('Identificador de licencia', required=True, help='Identificador proporcionado por soporte. Permite encontrar la licencia al pulsar Validar ahora.')
    xas_activation_key = fields.Char('Clave de activación', required=True, groups='base.group_system', help='Clave privada proporcionada por soporte. AS Shield la usa para solicitar la activación de esta base. Consérvala en privado.')
    xas_installation_id = fields.Char('Instalación de este servidor', compute='_xas_compute_installation', help='Identificador que AS Shield genera para este servidor. Soporte lo utiliza para reconocer y autorizar esta instalación.')
    xas_state_info = fields.Text('Estado', compute='_xas_compute_state', help='Indica si el permiso está vigente, si falta autorización o si hubo un problema al validar. Si aparece una fecha UTC, indica cuándo vence el permiso guardado.')
    _sql_constraints = [('xas_product_unique', 'UNIQUE(xas_product)', 'Configura una sola licencia para cada producto.')]

    xas_backup_pending = fields.Boolean(compute='_xas_compute_backup_pending', groups='base.group_system')

    def _xas_pending_backup(self):
        """Obtiene una solicitud de respaldo vigente a partir del permiso disponible."""
        self.ensure_one()
        state = self.env['ir.config_parameter'].sudo().get_param(self._xas_cache_key(self.xas_product), '{}')
        try:
            payload = json.loads(state).get('xas_lease', {}).get('xas_payload', {})
            pending = payload.get('xas_day_zero_request') or {}
            if (payload.get('xas_allow') and type(pending.get('expires')) is int
                    and pending['expires'] > time.time()
                    and re.fullmatch(r'[0-9a-f]{32}', pending.get('id', ''))
                    and isinstance(pending.get('recipient'), str)):
                return pending
        except (AttributeError, ValueError, TypeError):
            pass
        return {}

    @api.depends('xas_product')
    def _xas_compute_backup_pending(self):
        """Informa si hay una solicitud vigente para la licencia mostrada."""
        for record in self:
            record.xas_backup_pending = bool(record.xas_product and record._xas_pending_backup())

    def action_review_backup(self):
        """Consulta a ADMIN y abre el asistente de respaldo para la solicitud vigente."""
        if not self.env.user.has_group('base.group_system'):
            from odoo.exceptions import AccessError
            raise AccessError(_('Se requiere acceso de administrador.'))
        self.ensure_one()
        policy = xas_catalog().get(self.xas_product)
        if not policy:
            raise UserError(_('El producto no corresponde al catálogo de esta instalación.'))
        self._xas_ensure(policy, policy.get('xas_probe_module', '*'), xas_force_online=True)
        pending = self._xas_pending_backup()
        if not pending:
            raise UserError(_('No hay una solicitud de respaldo pendiente de ADMIN.'))
        wizard = self.env['xas.shield.day.zero'].sudo().create({
            'grant': pending['id'], 'product': self.xas_product, 'backup_only': True,
            'recipient': pending['recipient'], 'upload_deadline': pending['expires']})
        return wizard._dialog()

    def _xas_compute_installation(self):
        """Muestra los datos de la identidad local utilizados para registrar esta instalación."""
        # Lee la identidad externa y muestra sus datos de registro en la ficha.
        try:
            xas_value = xas_identity()[1]['xas_installation_id']
        except (OSError, ValueError, KeyError):
            xas_value = 'Error al cargar identidad externa; solicita revisión técnica.'
        for xas_record in self:
            xas_record.xas_installation_id = xas_value

    def _xas_compute_state(self):
        """Resume para Odoo el estado del permiso local y su vigencia."""
        # Lee el estado local de cada producto para presentar su vigencia en Odoo.
        for xas_record in self:
            self.env.cr.execute('SELECT value FROM ir_config_parameter WHERE key=%s', (xas_record._xas_cache_key(xas_record.xas_product),))
            xas_row = self.env.cr.fetchone()
            xas_state = json.loads(xas_row[0]) if xas_row else {}
            xas_payload = (xas_state.get('xas_lease') or {}).get('xas_payload') or {}
            if not xas_payload:
                xas_record.xas_state_info = 'Pendiente de validar. Instala el paquete protegido y pulsa Validar ahora.'
            elif xas_payload.get('xas_version') != 2 or xas_payload.get('xas_installation_id') != xas_record.xas_installation_id:
                xas_record.xas_state_info = 'Se requiere validar y autorizar esta instalación en ADMIN.'
            elif not xas_payload.get('xas_allow'):
                xas_record.xas_state_info = 'Instalación pendiente o revocada. Solicita autorización en ADMIN y vuelve a pulsar Validar ahora.'
            elif int(time.time()) >= xas_payload.get('xas_expires_at', 0):
                xas_record.xas_state_info = 'Permiso vencido. Conecta Internet y pulsa Validar ahora.'
            else:
                xas_expiry = datetime.fromtimestamp(xas_payload['xas_expires_at'], timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
                xas_record.xas_state_info = 'Permiso firmado válido hasta: ' + xas_expiry

    @api.model
    def _xas_cache_key(self, xas_product):
        """Construye la clave con la que se guarda el estado de un producto en la base."""
        if not isinstance(xas_product, str) or not re.fullmatch('[A-Za-z0-9_.-]{1,80}', xas_product):
            raise UserError(_('Producto de licencia inválido.'))
        return 'xas_as_shield.xas_lease.' + xas_product

    @api.model
    def _xas_ensure(self, xas_policy, xas_module, xas_force_online=False, xas_access_check=False, xas_delivery=False):
        """Comprueba si esta base puede usar el módulo y devuelve el permiso verificado.

        La política contiene el producto, la URL de ADMIN y su clave pública.
        El método revisa el permiso guardado y consulta a ADMIN cuando corresponde.
        Si no hay autorización válida, detiene la operación con un error de Odoo.

        xas_force_online exige una respuesta nueva, como al pulsar Validar ahora.
        xas_access_check activa la revisión periódica del acceso a Odoo.
        xas_delivery pide también la clave que permite descifrar un módulo.
        """
        # 1. Revisa la dirección de ADMIN antes de enviar las credenciales. Exige HTTPS,
        #    salvo cuando se habilita explícitamente el laboratorio en este equipo.
        xas_parsed = urlsplit(xas_policy['xas_server_url'])
        if xas_parsed.scheme != 'https' and (not (xas_policy.get('xas_test_local_http') is True and xas_parsed.hostname in ('127.0.0.1', 'localhost'))):
            raise UserError(_('El servidor de licencias debe usar HTTPS.'))
        if xas_parsed.username or xas_parsed.password or xas_parsed.query or xas_parsed.fragment:
            raise UserError(_('La URL de licencias no debe incluir credenciales ni parámetros.'))
        # 2. Carga la identidad privada de este servidor. Se usará para firmar la petición.
        #    Solo los datos públicos de la identidad acompañan la solicitud.
        try:
            xas_private, xas_identity_data = xas_identity()
        except (OSError, ValueError, KeyError) as xas_exception:
            raise UserError("No se pudo cargar la identidad externa AS Shield. Solicita revisión del servidor.") from xas_exception
        xas_now = int(time.time())
        xas_error = None
        xas_grant = None
        # 3. Elige dónde guardar el permiso. El permiso general se guarda por producto.
        #    Si se pide una clave de entrega, se usa otra entrada para ese módulo.
        xas_key = self._xas_cache_key(xas_policy['xas_product'])
        if xas_delivery:
            xas_key = xas_key.replace('.xas_lease.', '.xas_delivery.') + ':' + xas_module
        # 4. Si se pide la clave de un módulo cifrado, lee o genera el secreto y lo combina con
        #    la identidad para obtener una clave de intercambio. ADMIN recibe su parte pública.
        xas_recipient = None
        if xas_delivery:
            try:
                # Solo las solicitudes de entrega necesitan la clave pública X25519.
                xas_load_installation_secret()
                xas_recipient = xas_public_exchange(xas_exchange_key(xas_private))
            except OSError as error:
                raise UserError(_("No se pudo guardar o leer el secreto AS Shield. Revisa los permisos del servicio.")) from error
            except ValueError as error:
                raise UserError(str(error)) from error
        # 5. Abre una transacción independiente para guardar la validación, aunque
        #    la operación de Odoo que la solicitó termine con un error.
        with self.env.registry.cursor() as xas_cr:
            # Odoo usa REPEATABLE READ. Si el bloqueo espera a otra validación,
            # la instantánea tomada al pedirlo puede quedar desactualizada.
            # Con READ COMMITTED, la lectura posterior al bloqueo ve lo que
            # confirmó la validación anterior y el UPSERT puede actualizar esa fila.
            # Configura el aislamiento antes de la primera consulta y solo aquí.
            xas_cr.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
            env = api.Environment(xas_cr, SUPERUSER_ID, {})
            # El bloqueo coordina consultas simultáneas para el mismo permiso.
            xas_lock = int.from_bytes(hashlib.sha256(xas_key.encode()).digest()[:8], 'big', signed=True)
            xas_cr.execute('SELECT pg_advisory_xact_lock(%s)', (xas_lock,))
            # Busca las credenciales de activación configuradas para este producto.
            xas_cr.execute('SELECT xas_license_id,xas_activation_key FROM xas_as_shield_license_client WHERE xas_product=%s', (xas_policy['xas_product'],))
            xas_credentials = xas_cr.fetchone()
            if not xas_credentials:
                raise UserError(_('Configura el identificador y la clave de esta instalación para solicitar autorización.'))
            xas_license_id, xas_activation_key = xas_credentials
            # Lee el UUID que identifica la base. Su combinación con el nombre se convierte
            #  en una huella que el administrador puede comparar sin recibir el UUID en claro.
            xas_cr.execute("SELECT value FROM ir_config_parameter WHERE key='database.uuid'")
            xas_row = xas_cr.fetchone()
            if not xas_row or not xas_row[0]:
                raise UserError(_('La base no tiene UUID. Solicita revisión técnica.'))
            # Identifica la base por su UUID y nombre. La identidad del servidor se valida por separado.
            xas_database_id = hashlib.sha256((xas_row[0] + '\x00' + xas_cr.dbname).encode()).hexdigest()
            # 6. Lee el estado de la validación anterior. Si no existe o el JSON es inválido,
            #    empieza con un estado vacío.
            xas_cr.execute('SELECT value FROM ir_config_parameter WHERE key=%s', (xas_key,))
            xas_row = xas_cr.fetchone()
            try:
                xas_state = json.loads(xas_row[0]) if xas_row else {}
            except ValueError:
                xas_state = {}
            xas_last_seen = xas_state.get('xas_last_seen', 0)
            # Recupera el permiso guardado y verifica su firma antes de reutilizarlo.
            xas_lease = xas_state.get('xas_lease')
            xas_payload = None
            # Comprueba la firma y que el permiso pertenezca a esta base, producto, licencia e instalación.
            if xas_lease:
                try:
                    xas_payload = xas_verify(xas_lease, xas_policy['xas_public_key'], xas_database_id, xas_policy['xas_product'], xas_license_id, xas_now=xas_now, xas_installation_id=xas_identity_data['xas_installation_id'])
                except XasLeaseError:
                    xas_payload = None
            # Una rotación invalida la caja local, incluso dentro de su plazo.
            xas_previous_recipient = xas_state.get('xas_delivery_recipient')
            xas_changed_recipient = xas_delivery and xas_previous_recipient != xas_recipient and (
                xas_previous_recipient is not None or 'XAS_SHIELD_INSTALLATION_SECRET' in os.environ)
            # Si cambia la clave de intercambio, descarta el permiso anterior de entrega.
            #  La clave del módulo estaba cifrada para el destinatario anterior.
            if xas_changed_recipient:
                xas_lease = xas_payload = None
                xas_state.pop('xas_lease', None)
                xas_state['xas_delivery_recipient'] = xas_recipient
                xas_state['xas_next_attempt'] = 0
            # 7. Decide si necesita contactar a ADMIN. Esto ocurre si falta permiso o clave,
            #    si toca renovar o revisar el acceso, si hubo un rechazo, si retrocedió el reloj
            #    o si se pulsó Validar ahora.
            xas_missing_key = xas_delivery and not (xas_payload or {}).get('xas_delivery_key')
            xas_cached_modules = (xas_payload or {}).get('xas_modules', [])
            xas_missing_module = xas_module != '*' and '*' not in xas_cached_modules and xas_module not in xas_cached_modules
            xas_needs_contact = xas_missing_key or xas_missing_module or (xas_access_check and xas_now >= xas_state.get('xas_next_access_check', 0)) or xas_force_online or not xas_payload or xas_now >= xas_payload['xas_refresh_after'] or (not xas_payload['xas_allow']) or (xas_now < xas_last_seen - 300)
            # Espera antes de reintentar si la última consulta falló o aún no dio acceso.
            #  Una validación manual puede consultar de inmediato.
            if xas_needs_contact and (xas_force_online or xas_now >= xas_state.get('xas_next_attempt', 0)):
                # Recalcula las huellas antes de enviar credenciales a ADMIN.
                # Una alteración falla aquí, fuera del manejo de errores de red.
                from ..guard import xas_verify_integrity
                xas_verify_integrity(self.env, xas_policy)
                xas_state['xas_next_access_check'] = xas_now + 10
                # 8. Prepara la petición. Incluye las credenciales, la identidad pública y un
                #    identificador aleatorio que permite reconocer la respuesta de esta consulta.
                xas_nonce = secrets.token_urlsafe(24)
                xas_request_data = {'xas_license_id': xas_license_id, 'xas_activation_key': xas_activation_key, 'xas_database_id': xas_database_id, 'xas_product': xas_policy['xas_product'], 'xas_nonce': xas_nonce}
                xas_request_data.update(xas_identity_data, xas_version=2, xas_request_at=xas_now)
                xas_request_data['xas_day_zero_poll'] = True
                # Informa a ADMIN qué módulo se está validando, incluso sin solicitar su clave.
                if xas_module != '*':
                    xas_request_data['xas_requested_module'] = xas_module
                # La firma cubre la llave pública y la vincula con la instalación autenticada.
                xas_ssh_path = None
                try:
                    xas_ssh_path, xas_ssh_public = xas_sftp_identity()
                except (OSError, ValueError):
                    pass
                else:
                    xas_request_data['xas_sftp_public_key'] = xas_ssh_public
                # Informa a ADMIN qué módulo se está validando, incluso sin solicitar su clave.
                if xas_module != '*':
                    xas_request_data['xas_requested_module'] = xas_module
                if xas_delivery:
                    # Solo se envía la parte pública. El secreto permanece en el cliente.
                    xas_request_data.update(xas_delivery_module=xas_module,
                                            xas_exchange_key=xas_recipient)
                # Firma la solicitud para demostrar que esta instalación posee la clave privada.
                xas_request_data['xas_installation_signature'] = xas_b64(xas_private.sign(xas_canonical(xas_request_data)))
                try:
                    # Envía el JSON a ADMIN mediante POST, con tiempos límite y sin redirecciones.
                    xas_response = requests.post(xas_policy['xas_server_url'].rstrip('/') + '/xas-as-shield/v1/xas_lease', json=xas_request_data, timeout=(3, 5), allow_redirects=False, stream=True)
                    with xas_response:
                        if xas_response.status_code != 200:
                            raise ValueError('Servidor no disponible o credenciales rechazadas')
                        # Lee hasta 16 KiB más un byte para detectar una respuesta demasiado grande.
                        xas_data = xas_response.raw.read(16385, decode_content=True)
                        if len(xas_data) > 16384:
                            raise ValueError('Respuesta demasiado grande')
                        xas_candidate = json.loads(xas_data)
                    # Acepta el permiso solo si la firma, la base y el destinatario coinciden.
                    xas_new_payload = xas_verify(xas_candidate, xas_policy['xas_public_key'], xas_database_id, xas_policy['xas_product'], xas_license_id, xas_nonce=xas_nonce, xas_now=xas_now, xas_installation_id=xas_identity_data['xas_installation_id'])
                    # 9. Guarda cualquier respuesta firmada válida, incluso un rechazo. Así una
                    #    revocación confirmada sustituye al permiso que antes daba acceso.
                    if xas_ssh_path and xas_new_payload.get('xas_sftp'):
                        try:
                            xas_save_sftp_config(xas_policy, xas_new_payload['xas_sftp'], xas_ssh_path)
                        except (OSError, ValueError, KeyError, TypeError):
                            pass
                    xas_lease, xas_payload = (xas_candidate, xas_new_payload)
                    xas_state['xas_lease'] = xas_lease
                    if xas_delivery:
                        xas_state['xas_delivery_recipient'] = xas_recipient
                    xas_modules = xas_payload['xas_modules']
                    xas_missing_module = '*' not in xas_modules and xas_module not in xas_modules
                    xas_wait = (not xas_payload['xas_allow'] or xas_missing_module
                                or (xas_delivery and not xas_payload.get('xas_delivery_key')))
                    xas_state['xas_next_attempt'] = xas_now + (60 if xas_wait else 0)
                    xas_last_seen = xas_now
                # Si no llega una respuesta válida, conserva el permiso anterior, si lo había.
                #  La validación manual exige una respuesta nueva y muestra el error.
                except (requests.RequestException, ValueError, XasLeaseError, OSError):
                    # Ante un fallo de conexión, el permiso firmado anterior puede seguir vigente.
                    xas_state['xas_next_attempt'] = xas_now + 60
                    if xas_force_online:
                        xas_error = 'La instalación requiere conexión con el servidor de licencias y una respuesta válida. Revisa Internet y las credenciales.'
            # 10. Toma la decisión final con el permiso disponible. Comprueba vigencia,
            #     destinatario, estado de autorización y que el módulo esté incluido.
            if not xas_error:
                try:
                    if not xas_lease:
                        raise XasLeaseError('No existe autorización. Conecta Internet y valida la licencia.')
                    xas_grant = xas_authorize_cached(xas_lease, xas_policy['xas_public_key'], xas_database_id, xas_policy['xas_product'], xas_license_id, xas_module, xas_now=xas_now, xas_last_seen=xas_last_seen, xas_installation_id=xas_identity_data['xas_installation_id'])
                except XasLeaseError as exc:
                    xas_error = str(exc)
            # 11. Guarda la decisión y los plazos de la próxima consulta, también si hubo
            #     un rechazo. La transacción se confirma antes de devolver el error.
            xas_state.update(xas_last_seen=max(xas_now, int(xas_last_seen)), xas_policy=xas_policy, xas_module=xas_module)
            xas_cr.execute('INSERT INTO ir_config_parameter (key,value,create_uid,write_uid,create_date,write_date)\n                          VALUES (%s,%s,1,1,NOW(),NOW()) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value,write_date=NOW()', (xas_key, json.dumps(xas_state, sort_keys=True)))
            xas_cr.commit()
        # 12. Detiene la operación si hay un error. En caso de éxito devuelve el permiso.
        if xas_error:
            raise UserError(xas_error)
        return xas_grant

    def xas_action_validate(self):
        """Fuerza la validación en línea y renueva la entrega cifrada que corresponda."""
        self.ensure_one()
        self.env.cr.execute('SELECT value FROM ir_config_parameter WHERE key=%s', (self._xas_cache_key(self.xas_product),))
        xas_row = self.env.cr.fetchone()
        try:
            xas_state = json.loads(xas_row[0]) if xas_row else {}
        except ValueError:
            xas_state = {}
        xas_policy = xas_catalog().get(self.xas_product)
        if not xas_policy:
            xas_policy = xas_state.get('xas_policy')
        if not xas_policy:
            raise UserError(_('Primero agrega el paquete protegido correspondiente al producto en la carpeta de módulos.'))
        # Renovar el módulo utilizado, no otro incluido en el ZIP pero sin licencia.
        xas_module = xas_state.get('xas_module') or xas_policy.get('xas_probe_module', '*')
        grant = self._xas_ensure(xas_policy, xas_module, xas_force_online=True)
        for module in xas_policy.get('xas_encrypted_modules', []):
            if '*' in grant['xas_modules'] or module in grant['xas_modules']:
                key_grant = self._xas_ensure(xas_policy, module, xas_force_online=True, xas_delivery=True)
                if 'xas_delivery_key' not in key_grant:
                    raise UserError(_('El administrador aún no ha publicado la clave de esta entrega.'))
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {'title': 'Licencia validada', 'message': 'La base está autorizada.', 'type': 'success', 'sticky': False}}

    xas_sftp_last_attempt = fields.Datetime('Última revisión SFTP', readonly=True, help='Fecha y hora de la última vez que Odoo intentó revisar las entregas del producto por SFTP.')
    xas_sftp_last_version = fields.Char('Última entrega descargada', readonly=True, help='Identificador de la última entrega verificada por AS Shield. Consulta el estado de descarga para saber si se aplicó.')
    xas_sftp_download_status = fields.Char('Estado de descarga', readonly=True, help='Resultado de la última revisión o instalación. Aplicada significa que la actualización se instaló. También puede indicar que está en cola o que hubo un error.')

    @api.model
    def _xas_ensure_worker(self):
        """Recupera al trabajador si terminó. Las bases del mismo Odoo comparten el bloqueo."""
        from ..worker import context, ensure
        ensure()
        instance = context()
        if instance:
            root = instance[0]
            for license in self.sudo().search([]):
                project = license.xas_product
                if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', project):
                    continue
                result = root / (project + '.result')
                if result.is_file() and not any((root / (project + ext)).exists()
                                                for ext in ('.request', '.working')):
                    status, version = json.loads(result.read_text())
                    values = {'xas_sftp_download_status': status}
                    if version:
                        values['xas_sftp_last_version'] = version
                    if any(license[field] != value for field, value in values.items()):
                        license.write(values)

    @api.model
    def _xas_cron_download(self):
        """Revisa las entregas diarias y registra el resultado de cada producto.

        La descarga y la instalación ocurren en el trabajador después del commit.
        """

        catalogue = xas_catalog()
        folder = _xas_identity_path().parent
        for license in self.sudo().search([]):
            policy = catalogue.get(license.xas_product)
            if not policy or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', license.xas_product):
                continue
            config_path = folder / (license.xas_product + '.sftp.json')
            values = {'xas_sftp_last_attempt': fields.Datetime.now()}
            apply_state = folder / (license.xas_product + '.service-updates')
            try:
                # La primera consulta a ADMIN registra la llave y obtiene el destino firmado.
                if not config_path.is_file():
                    license._xas_ensure(policy, policy.get('xas_probe_module', '*'), xas_force_online=True)
                if config_path.is_file():
                    config = json.loads(config_path.read_text())
                    if config['project'] != license.xas_product or config['public_key'] != policy['xas_public_key']:
                        raise ValueError('La configuración SFTP no corresponde al producto.')
                    from ..worker import enqueue
                    # El trabajador independiente sobrevive al reinicio. Encolar
                    # después del commit permite que termine primero el cron de Odoo.
                    self.env.cr.postcommit.add(lambda project=license.xas_product: enqueue(project))
                    values['xas_sftp_download_status'] = 'Entrega en cola para el trabajador'
                else:
                    values['xas_sftp_download_status'] = 'Pendiente de destino SFTP en ADMIN'
            except UserError:
                values['xas_sftp_download_status'] = 'Pendiente de validar la licencia con ADMIN'
            except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile):
                values['xas_sftp_download_status'] = (
                    'Actualización pendiente de comprobación' if (apply_state / 'pending.json').is_file()
                    else 'No se pudo descargar o aplicar la entrega SFTP')
            license.write(values)

    @api.model
    def _xas_cron_refresh(self):
        """Actualiza en segundo plano los permisos registrados en la base."""
        # Recorre los permisos que ya se conocen e intenta renovarlos individualmente.
        self.env.cr.execute("SELECT value FROM ir_config_parameter WHERE key LIKE 'xas_as_shield.xas_lease.%'")
        for xas_row in self.env.cr.fetchall():
            try:
                xas_state = json.loads(xas_row[0])
                if xas_state.get('xas_policy'):
                    self._xas_ensure(xas_state['xas_policy'], xas_state.get('xas_module', '*'))
            except (ValueError, UserError):
                continue
