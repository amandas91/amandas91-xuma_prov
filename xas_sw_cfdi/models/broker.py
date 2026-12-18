import base64
import hashlib
import json
import re
from lxml import etree
import requests
from satcfdi.cfdi import CFDI
from satcfdi.pacs import Accept
from satcfdi.pacs import Document as PacDocument

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.l10n_mx_cfdi.services import cfdi_normalize, pac_registry
from .common import normalize_rfc, safe_pac_error, confirmed_receiver_rejection
from .inventory import central_only
from .child_account import account_lock

NS = '{http://www.sat.gob.mx/cfd/4}'
TFD = '{http://www.sat.gob.mx/TimbreFiscalDigital}'


def xml_identity(xml):
    if not isinstance(xml, bytes) or not 0 < len(xml) <= 5_000_000 or b'<!DOCTYPE' in xml.upper():
        raise UserError('El XML de timbrado no es válido.')
    try:
        root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))
        issuer = root.find(NS + 'Emisor')
        if (root.tag != NS + 'Comprobante' or issuer is None or not root.get('Sello')
                or not root.get('Certificado') or root.find('.//' + TFD + 'TimbreFiscalDigital') is not None):
            raise ValueError()
        rfc = normalize_rfc(issuer.get('Rfc'))
        seal = root.get('Sello')
        # El contenido fiscal no cambia por regenerar fecha o sello en un reintento.
        for name in ('Fecha', 'Sello', 'Certificado', 'NoCertificado'):
            root.attrib.pop(name, None)
        return rfc, seal, hashlib.sha256(etree.tostring(root, method='c14n')).hexdigest()
    except (ValueError, etree.XMLSyntaxError):
        raise UserError('Se requiere un CFDI 4.0 firmado con el CSD del emisor.') from None


class Stamp(models.Model):
    _name = 'xas.sw.stamp'
    _inherit = 'xas.sw.protected'
    _description = 'Solicitud durable de timbrado SW'
    _order = 'id desc'
    _rec_name = 'xas_key'
    xas_key = fields.Char(string='Documento de origen', required=True, index=True)
    xas_wallet_id = fields.Many2one('xas.sw.wallet', required=True, ondelete='restrict', string='Base y RFC')
    # Vacío en documentos históricos: fueron emitidos con la cuenta padre.
    xas_child_account_id = fields.Many2one('xas.sw.child.account', ondelete='restrict', string='Cuenta hija emisora', copy=False)
    xas_digest = fields.Char(required=True, string='Huella fiscal')
    xas_seal = fields.Char(string='Sello del emisor', groups='base.group_system', required=True)
    xas_company = fields.Char(string='Empresa emisora')
    xas_state = fields.Selection([('sending', 'Enviado: pendiente de confirmación'), ('uncertain', 'Requiere conciliación SW'),
        ('done', 'Timbrado'), ('released', 'Rechazo confirmado: reserva liberada')], required=True, string='Estado')
    xas_uuid = fields.Char(string='UUID', index=True)
    xas_xml = fields.Binary(string='XML timbrado', attachment=False, groups='base.group_system')
    xas_pdf = fields.Binary(string='PDF SW', attachment=False, groups='base.group_system')
    xas_metadata = fields.Json(groups='base.group_system')
    xas_error = fields.Text(string='Detalle seguro', help='Código, motivo, corrección y detalle seguro del servicio de timbrado.')
    xas_rejection_confirmed = fields.Boolean(string='Rechazo explícito verificado', readonly=True, copy=False)
    xas_original_key = fields.Char(string='Documento original', readonly=True, copy=False)
    xas_release_evidence = fields.Text(string='Evidencia del rechazo', readonly=True, copy=False)
    xas_released_by = fields.Many2one('res.users', string='Liberado por', readonly=True, copy=False)
    xas_released_at = fields.Datetime(string='Fecha de liberación', readonly=True, copy=False)

    def action_review_reservation(self):
        central_only(self.env)
        self.check_access('read')
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'xas.sw.reconcile.wizard',
            'view_mode': 'form', 'target': 'new', 'context': {'default_xas_stamp_id': self.id}}

    def _release_rejected(self, evidence):
        central_only(self.env)
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo administración puede liberar reservas.')
        self.ensure_one()
        if not isinstance(evidence, str) or len(evidence.strip()) < 20:
            raise UserError('Describe la evidencia verificable de que SW rechazó el documento sin timbrarlo.')
        wallet = self.xas_wallet_id
        identity = '%s:%s:%s' % (wallet.xas_database, wallet.xas_rfc, wallet.xas_environment)
        with account_lock(self.env, identity):
            stock = self.env['xas.sw.stock']._locked(wallet.xas_environment)
            self.env.cr.execute('SELECT id FROM xas_sw_stamp WHERE id=%s FOR UPDATE', (self.id,))
            self.invalidate_recordset()
            if self.xas_state == 'released':
                return True
            if self.xas_state != 'uncertain' or self.xas_uuid or self.xas_xml:
                raise UserError('Sólo se libera una solicitud incierta sin UUID ni XML timbrado. Un envío en curso debe terminar primero.')
            original = self.xas_key
            wallet._move('release:%s' % self.id, 'release', 1, original, self.xas_company)
            stock._change(xas_reserved=stock.xas_reserved - 1)
            self._write_internal({'xas_state': 'released', 'xas_original_key': original,
                'xas_key': original + ':rejected:%s' % self.id,
                'xas_error': (self.xas_error or '').replace(' La reserva se conserva; requiere conciliación.', '') + ' Rechazo confirmado; reserva liberada.',
                'xas_release_evidence': evidence.strip(), 'xas_released_by': self.env.uid,
                'xas_released_at': fields.Datetime.now()})
        return True

    _key_unique = models.Constraint('UNIQUE(xas_wallet_id, xas_key)', 'Este documento ya tiene una solicitud de timbrado.')
    _uuid_unique = models.Constraint('UNIQUE(xas_uuid)', 'Este UUID ya fue registrado.')

    def _result(self):
        return {'status': 'published', 'uuid': self.xas_uuid, 'tracking_id': self.xas_uuid,
            'xml': base64.b64decode(self.xas_xml), 'pdf': base64.b64decode(self.xas_pdf) if self.xas_pdf else None,
            'stamp_meta': self.xas_metadata}

    def _complete(self, document, seal):
        if self.xas_state == 'released':
            raise UserError('La reserva fue liberada. Revisa cualquier UUID posterior con administración.')
        result = cfdi_normalize.normalize_pac_document(document)
        root = etree.fromstring(result['xml'], etree.XMLParser(resolve_entities=False, no_network=True))
        timbre = root.find('.//' + TFD + 'TimbreFiscalDigital')
        issuer = root.find(NS + 'Emisor')
        if (timbre is None or not timbre.get('UUID') or issuer is None
                or issuer.get('Rfc') != self.xas_wallet_id.xas_rfc
                or root.get('Sello') != seal or timbre.get('SelloCFD') != seal):
            raise UserError('La respuesta SW no corresponde al CFDI enviado; requiere conciliación.')
        uuid = timbre.get('UUID').upper()
        wallet = self.xas_wallet_id
        stock = self.env['xas.sw.stock']._locked(wallet.xas_environment)
        self.env.cr.execute('SELECT id FROM xas_sw_stamp WHERE id=%s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        if self.xas_state == 'done':
            if self.xas_uuid != uuid:
                raise UserError('La solicitud ya tiene otro UUID confirmado. Revisa la conciliación.')
            return
        wallet.invalidate_recordset()
        wallet._move('consume:%s' % self.id, 'consume', 1, self.xas_key, self.xas_company, uuid)
        stock._change(xas_reserved=stock.xas_reserved - 1, xas_consumed=stock.xas_consumed + 1)
        self._write_internal({'xas_state': 'done', 'xas_uuid': uuid,
            'xas_xml': base64.b64encode(result['xml']),
            'xas_pdf': base64.b64encode(result['pdf']) if result.get('pdf') else False,
            'xas_metadata': json.loads(json.dumps(result.get('stamp_meta', {}), default=str)), 'xas_error': False})

    def _recover_uuid(self, uuid):
        central_only(self.env)
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo administración puede conciliar solicitudes SW.')
        self.ensure_one()
        if not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', uuid or ''):
            raise UserError('Indica un UUID válido obtenido del portal SW.')
        broker = self.env['xas.sw.broker']
        if self.xas_wallet_id.xas_environment != broker._environment():
            raise UserError('Selecciona el mismo ambiente en que se envió la solicitud.')
        self.env['xas.sw.stock']._locked(self.xas_wallet_id.xas_environment)
        self.env.cr.execute('SELECT id FROM xas_sw_stamp WHERE id=%s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        if self.xas_state == 'done':
            return True
        if self.xas_state == 'released':
            raise UserError('Esta reserva ya fue liberada; no se puede consumir nuevamente.')
        try:
            document = pac_registry.build_pac(broker._service(stamp=self)).recover(uuid, accept=Accept.XML)
            if isinstance(document, dict):
                data = document.get('data') or {}
                xml = data.get('cfdi') or data.get('xml') or document.get('xml')
                if not isinstance(xml, (bytes, str)):
                    raise ValueError('XML no disponible')
                if isinstance(xml, str):
                    xml = xml.encode() if xml.lstrip().startswith('<') else base64.b64decode(xml, validate=True)
                document = PacDocument(document_id=uuid, xml=xml, pdf=None)
            self._complete(document, self.xas_seal)
        except Exception:
            raise UserError('No se recuperó un XML verificable para esta solicitud. Se conserva la reserva.') from None
        return {'type': 'ir.actions.client', 'tag': 'reload'}


class Broker(models.AbstractModel):
    _name = 'xas.sw.broker'
    _description = 'Intermediario central SW Sapien'

    @api.model
    def _environment(self):
        central_only(self.env)
        value = ('test' if self.env.context.get('xas_sw_force_test') is True else
                 self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.environment', 'test'))
        if value not in ('test', 'production'):
            raise UserError('Configura un ambiente SW válido.')
        return value

    @api.model
    def _service(self, wallet=None, stamp=None):
        central_only(self.env)
        if stamp and stamp.xas_child_account_id:
            child = stamp.xas_child_account_id
            if child.xas_wallet_id != stamp.xas_wallet_id:
                raise AccessError('El documento no pertenece a la cuenta hija indicada.')
            return child._service()
        if wallet and not stamp:
            return self._child_account(wallet)._service()
        params = self.env['ir.config_parameter'].sudo()
        environment = stamp.xas_wallet_id.xas_environment if stamp else self._environment()
        token = params.get_param('xas_sw_cfdi.%s.token' % environment, '')
        if stamp:
            token = params.get_param('xas_sw_cfdi.%s.legacy_parent_token' % environment) or token
        if not token:
            raise UserError('Falta configurar el token de la cuenta administradora SW del ambiente seleccionado.')
        return self.env['l10n_mx_cfdi.cfdi_service'].new({'name': 'Cuenta central SW', 'provider': 'swsapien',
            'sandbox_mode': environment == 'test', 'pac_token': token})

    def _child_account(self, wallet):
        # El correo de alta procede del registro central, no de un campo
        # editable de la empresa cliente ni de parámetros del navegador.
        email = self.env.context.get('xas_sw_issuer_email')
        if wallet.xas_database != self.env.cr.dbname:
            instance = self.env['xas.tuerp.customer.instance'].search([
                ('xas_database_name', '=', wallet.xas_database), ('state', '=', 'active')], limit=1)
            email = instance.xas_email
        return self.env['xas.sw.child.account']._ensure(wallet,
            self.env.context.get('xas_sw_issuer_name'), email)

    def _provision(self, database, rfc):
        child = self._child_account(self._wallet(database, rfc))
        child._service()
        # La respuesta nunca contiene credenciales del PAC.
        return {'state': child.xas_state, 'balance': child.xas_wallet_id.xas_balance,
            'reserved': child.xas_wallet_id.xas_reserved, 'consumed': child.xas_wallet_id.xas_consumed,
            'environment': child.xas_environment}

    def _check_database(self, database):
        central_only(self.env)
        if database == self.env.cr.dbname:
            return
        if 'xas.tuerp.customer.instance' not in self.env:
            raise AccessError('La base administradora necesita el registro de instancias TU ERP.')
        instance = self.env['xas.tuerp.customer.instance'].search([
            ('xas_database_name', '=', database), ('state', '=', 'active')], limit=1)
        if not instance:
            raise AccessError('La base no está registrada y activa en TU ERP.')

    def _wallet(self, database, rfc):
        self._check_database(database)
        environment = self._environment()
        self.env['xas.sw.stock']._locked(environment)
        return self.env['xas.sw.wallet']._get(database, rfc, environment)

    def _offers(self, database, rfc=''):
        # Consultar precios no crea un saldo ni habilita timbrado o compras.
        self._check_database(database)
        plans = self.env['xas.sw.plan'].search([])
        if self._environment() == 'production':
            plans = plans.filtered(lambda p: not p.xas_demo)
        return {'environment': self._environment(),
            'plans': [(p.id, '%s · %s timbres · $%s MXN' %
                (p.name, format(p.xas_quantity, ','), format(p.xas_price, ',.2f'))) for p in plans]}

    def _catalogue(self, database, rfc):
        wallet = self._wallet(database, rfc)
        self._child_account(wallet)
        self.env['xas.sw.stock']._locked(wallet.xas_environment)._sync_remote()
        offers = self._offers(database, rfc)
        return {'balance': wallet.xas_balance, 'reserved': wallet.xas_reserved,
            'consumed': wallet.xas_consumed, 'blocked': wallet.xas_blocked,
            'environment': wallet.xas_environment,
            'payment_pending': bool(self.env['xas.sw.order'].search_count([
                ('xas_wallet_id', '=', wallet.id), '|', ('xas_state', '=', 'paid_waiting_stock'),
                '&', ('xas_state', '=', 'pending'), ('create_date', '>=', fields.Datetime.subtract(fields.Datetime.now(), hours=1))])),
            'delivery_pending': sum(self.env['xas.sw.order'].search([
                ('xas_wallet_id','=',wallet.id), ('xas_state','=','credited'),
                ('xas_sw_delivery_state','in',['pending','sending','uncertain'])]).mapped('xas_quantity')),
            'plans': offers['plans'],
            'history': [{'date': str(row.create_date), 'kind': dict(row._fields['xas_kind'].selection)[row.xas_kind],
                'quantity': row.xas_quantity, 'reference': row.xas_reference, 'uuid': row.xas_uuid or ''}
                for row in self.env['xas.sw.ledger'].search([('xas_wallet_id', '=', wallet.id)], limit=20)]}

    def _purchase(self, database, rfc, plan_id):
        wallet = self._wallet(database, rfc)
        self._child_account(wallet)
        plan = self.env['xas.sw.plan'].browse(int(plan_id)).exists()
        if not plan:
            raise UserError('La bolsa ya no está disponible.')
        return self.env['xas.sw.order']._new_checkout(wallet, plan)

    def _stamp(self, database, rfc, key, company, xml, sandbox):
        central_only(self.env)
        # Serializa la cuenta durante reserva, abono y timbrado incluso si
        # el cursor central confirma su transacción antes de llamar al PAC.
        identity = '%s:%s:%s' % (database, normalize_rfc(rfc), self._environment())
        with account_lock(self.env, identity):
            return self._stamp_locked(database, rfc, key, company, xml, sandbox)

    def _stamp_locked(self, database, rfc, key, company, xml, sandbox):
        """Sólo en cursor central propio. Commit antes de SW impide reenvíos tras rollback local."""
        if sandbox != (self._environment() == 'test'):
            raise UserError('El ambiente del servicio cliente no coincide con la cuenta central SW.')
        parsed_rfc, seal, digest = xml_identity(xml)
        if parsed_rfc != normalize_rfc(rfc):
            raise AccessError('El RFC del XML no coincide con el saldo solicitado.')
        wallet = self._wallet(database, rfc)
        stamps = self.env['xas.sw.stamp']
        job = stamps.search([('xas_wallet_id', '=', wallet.id), ('xas_key', '=', key)], limit=1)
        if job:
            if job.xas_state == 'done':
                if job.xas_digest != digest:
                    return {'error': 'Esta factura ya fue timbrada con UUID %s. El contenido actual es diferente; no se emitirá otro CFDI automáticamente.' % job.xas_uuid}
                return job._result()
            # Los intentos históricos conservan el diagnóstico seguro original.
            explicit_rejection = job.xas_rejection_confirmed or (
                job.xas_state == 'uncertain' and (job.xas_error or '').startswith(('Respuesta SW HTTP 400 · CFDI40145.', 'Respuesta SW HTTP 400 · CFDI40161.', 'Respuesta SW HTTP 400 · CFDI40179.', 'Respuesta SW HTTP 400 · FECHA401.')))
            if explicit_rejection:
                same_content = job.xas_digest == digest
                job._release_rejected('Revisión automática al generar CFDI: rechazo explícito SW HTTP 400 por validación fiscal, sin UUID ni XML timbrado. Se conserva el diagnóstico original del intento y se libera únicamente su reserva.')
                self.env.cr.commit()
                if same_content:
                    return {'error': 'El intento anterior fue rechazado por una validación fiscal. Su reserva ya está liberada.\n\n%s\n\nCorrige los datos antes de generar el CFDI; no se repitió el mismo envío.' % (job.xas_error or 'Consulta el detalle de la solicitud anterior.')}
            else:
                return {'error': 'La solicitud #%s aún no tiene un resultado confirmado. %s No se reenviará hasta conciliar el resultado para evitar duplicar la factura.' % (job.id, job.xas_error or 'Sin confirmación del servicio de timbrado.')}
        stock = self.env['xas.sw.stock']._locked(wallet.xas_environment)
        if stock.xas_available < 1:
            raise UserError('La cuenta central no tiene inventario disponible.')
        self._check_stamp_entitlement(wallet)
        child = self._child_account(wallet)
        job, pac = self._prepare_stamp_job(wallet, child, key, company, digest, seal)
        self.env.cr.commit()
        try:
            # Sin issue(): el XML ya está firmado en la base cliente; nunca se envía su llave privada.
            document = pac.stamp(CFDI.from_string(xml), accept=Accept.XML, ref_id='TUERP-SW-%s' % job.id)
            job._complete(document, seal)
            self.env.cr.commit()
            return job._result()
        except Exception as error:
            detail = safe_pac_error(error)
            rejected = confirmed_receiver_rejection(error)
            self.env.cr.rollback()
            job = stamps.browse(job.id).exists()
            if job:
                if job.xas_state == 'done':
                    return job._result()
                job._write_internal({'xas_state': 'uncertain',
                    'xas_error': detail + ' La reserva se conserva; requiere conciliación.'})
                if rejected:
                    job._write_internal({'xas_rejection_confirmed': True})
                    job._release_rejected('Rechazo explícito SW HTTP 400 por validación fiscal recibido al enviar este intento. No contiene resultado de timbrado. Liberación automática sin reenviar el XML.')
                self.env.cr.commit()
                if rejected:
                    return {'error': detail + '\n\nLa reserva fue liberada automáticamente. Aplica la corrección indicada y vuelve a generar el CFDI con los datos actuales.'}
            return {'error': 'No se confirmó el timbrado de la solicitud SW #%s. %s '
                'Conservamos la reserva para conciliar con SW, sin duplicar el envío.' % (job.id, detail)}

    def _check_stamp_entitlement(self, wallet):
        if wallet.xas_blocked or wallet.xas_balance < 1:
            raise UserError('Saldo insuficiente o bloqueado para este RFC y base.')

    def _prepare_stamp_job(self, wallet, child, key, company, digest, seal):
        # Antes de transferir saldo, comprobar que podemos autenticar a la
        # hija con la contraseña durable; nunca rotar claves de terceros.
        child._service()
        child._ensure_stamp_balance()
        # El alta y el abono confirman transacciones: se vuelve a bloquear
        # inventario y refrescar saldo antes de reservar el documento.
        stock = self.env['xas.sw.stock']._locked(wallet.xas_environment)
        wallet.invalidate_recordset()
        if stock.xas_available < 1:
            raise UserError('La cuenta central no tiene inventario disponible.')
        # Los commits limpian la caché de registros new(): construir el
        # servicio en memoria después del alta/abono conserva su token.
        pac = pac_registry.build_pac(child._service())
        job = self.env['xas.sw.stamp']._create_internal({'xas_key': key, 'xas_wallet_id': wallet.id,
            'xas_child_account_id': child.id,
            'xas_digest': digest, 'xas_seal': seal, 'xas_company': company, 'xas_state': 'sending'})
        wallet._move('reserve:%s' % job.id, 'reserve', 1, key, company)
        stock._change(xas_reserved=stock.xas_reserved + 1)
        return job, pac

    def _owned_stamp(self, database, rfc, uuid):
        self._check_database(database)
        # La consulta/cancelación conserva ambiente y cuenta del documento,
        # aunque el usuario haya cambiado después el modo de pruebas.
        stamp = self.env['xas.sw.stamp'].search([
            ('xas_wallet_id.xas_database', '=', database),
            ('xas_wallet_id.xas_rfc', '=', normalize_rfc(rfc)),
            ('xas_uuid', '=', str(uuid).upper()), ('xas_state', '=', 'done')], limit=1)
        if not stamp:
            raise AccessError('El UUID no pertenece a esta base y RFC dentro del servicio central.')
        return stamp

    def _document(self, database, rfc, uuid, kind):
        stamp = self._owned_stamp(database, rfc, uuid)
        if kind == 'xml':
            return base64.b64decode(stamp.xas_xml)
        return base64.b64decode(stamp.xas_pdf) if stamp.xas_pdf else None

    def _cancel(self, database, rfc, uuid, reason, replacement=None):
        stamp = self._owned_stamp(database, rfc, uuid)
        # Se conserva la cuenta original, incluso en documentos históricos.
        try:
            return self._service(stamp=stamp).cancel_cfdi(base64.b64decode(stamp.xas_xml), reason,
                uuid_replacement=replacement, document_id=stamp.xas_uuid)
        except Exception as error:
            if getattr(error, 'response', None) is not None:
                raise UserError(safe_pac_error(error)) from None
            raise

    def _status(self, database, rfc, uuid):
        stamp = self._owned_stamp(database, rfc, uuid)
        cfdi = CFDI.from_string(base64.b64decode(stamp.xas_xml))
        try:
            return self._service(stamp=stamp).check_cfdi_status(stamp.xas_uuid, rfc, cfdi['Receptor']['Rfc'], cfdi['Total'])
        except Exception as error:
            if getattr(error, 'response', None) is not None:
                raise UserError(safe_pac_error(error)) from None
            raise

    def action_refresh_sw_balance(self):
        central_only(self.env)
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo administración puede consultar el saldo central SW.')
        stock = self.env['xas.sw.stock']._locked(self._environment())._sync_remote()
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': 'Disponibilidad sincronizada', 'message': '%s timbres en SW; %s disponibles para nuevas bolsas. Los saldos de clientes se conservan.' % (stock.xas_remote_balance, stock.xas_remote_sellable), 'type': 'info'}}
