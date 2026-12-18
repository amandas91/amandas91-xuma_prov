import base64
from datetime import datetime, timedelta
from satcfdi.transform import get_timezone
from markupsafe import Markup, escape
from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError, RedirectWarning
from odoo.modules.registry import Registry
from odoo.addons.xas_sw_cfdi.models.common import normalize_rfc


def managed(env):
    return env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.enabled', 'False') == 'True'


class Client(models.AbstractModel):
    _name = 'xas.sw.client'
    _description = 'Acceso autenticado al servicio central de timbres'

    def _call(self, operation, issuer_company, **values):
        if operation == 'demo':
            raise AccessError('El acceso a la base de tours está reservado a administración.')
        if self.env.user.share or issuer_company.id not in self.env.companies.ids:
            raise AccessError('Selecciona una empresa autorizada.')
        if not (self.env.user.has_group('account.group_account_invoice') or self.env.user.has_group('base.group_system')):
            raise AccessError('Se requieren permisos de facturación para administrar timbres.')
        if not managed(self.env) and operation not in ('demo', 'offers'):
            raise UserError('El intermediario SW todavía no está habilitado en esta base.')
        try:
            rfc = normalize_rfc(issuer_company.vat) if operation not in ('demo', 'offers') else ''
        except ValueError as error:
            raise UserError(str(error)) from None
        database = self.env.cr.dbname
        central_db = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        # Los métodos centrales son privados; ni base ni RFC provienen del navegador.
        with Registry(central_db).cursor() as cursor:
            central = api.Environment(cursor, SUPERUSER_ID, {})
            broker = central['xas.sw.broker'].with_context(
                xas_sw_issuer_name=issuer_company.name,
                xas_credit_actor='%s (%s)' % (self.env.user.display_name, self.env.user.login),
                xas_sw_issuer_email=issuer_company.email or '')
            # Un servicio sandbox usa siempre el token y saldo de pruebas, aunque
            # la administración esté operando normalmente en producción.
            if ((operation == 'stamp' and values.get('sandbox') is True)
                    or self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.demo_mode', 'False') == 'True'):
                broker = broker.with_context(xas_sw_force_test=True)
            methods = {'catalogue': broker._catalogue, 'purchase': broker._purchase,
                'stamp': broker._stamp, 'cancel': broker._cancel, 'document': broker._document,
                'status': broker._status, 'demo': broker._open_demo, 'offers': broker._offers,
                'provision': broker._provision}
            if operation not in methods:
                raise AccessError('Operación de timbres no permitida.')
            result = methods[operation](database, rfc, **values)
            cursor.commit()
        if isinstance(result, dict) and result.get('package_confirmation'):
            quote = result['package_confirmation']
            action = self.env.ref('xas_app_credits.action_confirm_credits')
            raise RedirectWarning(
                'Para este CFDI se utilizará 1 timbre de su bolsa de timbres. '
                'Actualmente dispone de %s. No se descontarán créditos de aplicaciones.' % quote['available'],
                action.id, 'Revisar timbrado', {'default_funding': 'stamps',
                'default_stamp_quantity': 1, 'default_stamp_available': quote['available'],
                'default_reference': quote['key'], 'default_units': 0,
                'default_action_name': 'Timbrado CFDI', 'default_company_id': issuer_company.id})
        if isinstance(result, dict) and result.get('credit_confirmation'):
            quote = result['credit_confirmation']
            action = self.env.ref('xas_app_credits.action_confirm_credits', raise_if_not_found=False)
            if not action:
                raise UserError('Actualice el servicio de créditos antes de confirmar esta operación.')
            raise RedirectWarning(
                (('Eligió utilizar créditos de prueba. Este CFDI requiere %s créditos de aplicaciones. ' if quote.get('test_funding_selected') else 'Su bolsa ya no tiene timbres disponibles. Este CFDI requiere %s créditos de aplicaciones. ')
                + 'Revise y confirme este consumo antes de continuar.') % quote['units'],
                action.id, 'Revisar consumo de créditos',
                {'default_test_funding_selected': bool(quote.get('test_funding_selected')), 'default_funding': 'credits', 'default_token': quote['token'], 'default_reference': quote['key'],
                 'default_units': quote['units'], 'default_action_name': quote.get('action', 'Timbrado CFDI'), 'default_company_id': issuer_company.id})
        if isinstance(result, dict) and result.get('error'):

            raise UserError(result['error'])
        return result


class Service(models.Model):
    _inherit = 'l10n_mx_cfdi.cfdi_service'

    provider = fields.Selection(selection=[('swsapien', 'SW Sapien')], default='swsapien')

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(values, provider='swsapien') for values in vals_list])

    def write(self, values):
        if 'provider' in values:
            values = dict(values, provider='swsapien')
        return super().write(values)

    @api.model
    def _sw_normalize_providers(self):
        # Conservar servicios, emisores, certificados y ambiente existentes.
        services = self.sudo().search([('provider', '!=', 'swsapien')])
        services.write({'provider': 'swsapien'})
        return len(services)

    def _sw_managed(self):
        # Las definiciones centrales en memoria no son servicios del cliente.
        # Deshabilitar el intermediario no habilita otro PAC como alternativa.
        return bool(self.id)

    def _sw_issuer_company(self, issuer):
        if not issuer or not issuer.company_id or issuer.service_id != self:
            raise UserError('El emisor no corresponde al servicio de timbrado.')
        company = issuer.company_id
        if company.id not in self.env.companies.ids or normalize_rfc(issuer.vat) != normalize_rfc(company.vat):
            raise AccessError('El RFC del emisor debe coincidir con su empresa autorizada.')
        if self.provider != 'swsapien':
            self.sudo().write({'provider': 'swsapien'})
        return company

    def create_cfdi(self, cfdi, issuer=None):
        self.ensure_one()
        if not self._sw_managed():
            return super().create_cfdi(cfdi, issuer=issuer)
        company = self._sw_issuer_company(issuer)
        document = self.env['l10n_mx_cfdi.document'].browse(self.env.context.get('xas_sw_document', 0)).exists()
        if not document or document.issuer_id != issuer:
            raise UserError('Inicia el timbrado desde el documento CFDI para conservar la identidad del reintento.')
        document.check_access('write')
        if not hasattr(cfdi, 'sign'):
            raise UserError('Se requiere un comprobante CFDI válido.')
        if str(cfdi.get('Serie') or '') != str(document.serie or '') or str(cfdi.get('Folio') or '') != str(document.folio or ''):
            raise UserError('La serie y folio no coinciden con el documento de origen.')
        try:
            cfdi['Fecha'] = (datetime.now(get_timezone(str(cfdi.get('LugarExpedicion') or issuer.zip))) - timedelta(seconds=30)).replace(tzinfo=None)
        except Exception:
            raise UserError('No se pudo determinar la hora local del código postal de expedición. Revisa los datos de la empresa.') from None
        signer = self._get_csd_signer(issuer)
        cfdi.sign(signer)
        cfdi = cfdi.process() if hasattr(cfdi, 'process') else cfdi
        if document.related_invoice_id:
            key = 'account.move:%s' % document.related_invoice_id.id
        elif document.related_payment_id:
            key = 'account.payment:%s' % document.related_payment_id.id
        else:
            # Serie/folio identifica documentos recreados tras un rollback, sin depender del ID nuevo.
            if not document.serie or not document.folio:
                raise UserError('Asigna serie y folio antes de timbrar un CFDI independiente.')
            key = 'cfdi:%s:%s:%s' % (document.type, document.serie, document.folio)
        # No timbrar un origen recién creado que desaparecería si falla su transacción.
        # En particular POS debe terminar de guardar la factura antes del envío al PAC.
        with Registry(self.env.cr.dbname).cursor() as cursor:
            if document.related_invoice_id:
                cursor.execute('SELECT company_id FROM account_move WHERE id=%s', (document.related_invoice_id.id,))
            elif document.related_payment_id:
                cursor.execute('SELECT company_id FROM account_payment WHERE id=%s', (document.related_payment_id.id,))
            else:
                cursor.execute('SELECT issuer_id FROM l10n_mx_cfdi_document WHERE id=%s', (document.id,))
            persisted = cursor.fetchone()
        expected = company.id if document.related_invoice_id or document.related_payment_id else issuer.id
        if not persisted or persisted[0] != expected:
            raise UserError('Guarda primero el documento de origen y después solicita el timbrado. No se envió nada a SW.')
        credit_values = ({'credit_token': self.env.context.get('xas_credit_confirmation'),
                          'package_confirmed': self.env.context.get('xas_stamp_package_confirmed') is True}
                         if 'xas.app.credit.confirm' in self.env else {})
        if credit_values and self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.demo_mode', 'False') == 'True' and document.related_invoice_id:
            credit_values['test_funding'] = document.related_invoice_id.xas_sw_test_funding
        return self.env['xas.sw.client']._call('stamp', company, key=key, company=company.name,
            xml=cfdi.xml_bytes(), sandbox=self.env['ir.config_parameter'].sudo().get_param(
                'xas_sw_cfdi.demo_mode', 'False') == 'True', **credit_values)

    def cancel_cfdi(self, cfdi_or_xml, reason, uuid_replacement=None, issuer=None, document_id=None):
        self.ensure_one()
        if not self._sw_managed():
            return super().cancel_cfdi(cfdi_or_xml, reason, uuid_replacement=uuid_replacement,
                issuer=issuer, document_id=document_id)
        company = self._sw_issuer_company(issuer)
        cfdi = self._as_cfdi(cfdi_or_xml)
        uuid = cfdi.get('Complemento', {}).get('TimbreFiscalDigital', {}).get('UUID')
        replacement = uuid_replacement.uuid if hasattr(uuid_replacement, 'uuid') else uuid_replacement
        return self.env['xas.sw.client']._call('cancel', company, uuid=uuid, reason=reason, replacement=replacement)

    def get_cfdi_xml(self, tracking_id):
        if not self._sw_managed():
            return super().get_cfdi_xml(tracking_id)
        return {'Content': self.env['xas.sw.client']._call('document', self._sw_document_company(tracking_id), uuid=tracking_id, kind='xml')}

    def get_cfdi_pdf(self, tracking_id):
        if not self._sw_managed():
            return super().get_cfdi_pdf(tracking_id)
        # El reporte de Odoo genera el PDF; no se cobra otra operación a SW.
        pdf = self.env['xas.sw.client']._call('document', self._sw_document_company(tracking_id), uuid=tracking_id, kind='pdf')
        return {'Content': base64.b64encode(pdf).decode() if pdf else ''}

    def _sw_document_company(self, tracking_id):
        document = self.env['l10n_mx_cfdi.document'].search([
            ('issuer_id.service_id', '=', self.id), ('issuer_id.company_id', 'in', self.env.companies.ids),
            '|', ('uuid', '=ilike', str(tracking_id)), ('tracking_id', '=', str(tracking_id))], limit=1)
        if not document:
            raise AccessError('No se encontró un CFDI de este servicio en las empresas permitidas.')
        return self._sw_issuer_company(document.issuer_id)

    def check_cfdi_status(self, uuid, issuer_rfc, receiver_rfc, amount_total):
        if not self._sw_managed():
            return super().check_cfdi_status(uuid, issuer_rfc, receiver_rfc, amount_total)
        company = self._sw_document_company(uuid)
        if normalize_rfc(issuer_rfc) != normalize_rfc(company.vat):
            raise AccessError('El RFC no coincide con la empresa activa.')
        return self.env['xas.sw.client']._call('status', company, uuid=uuid)


class Document(models.Model):
    _inherit = 'l10n_mx_cfdi.document'

    def publish(self, cfdi):
        self.ensure_one()
        return super(Document, self.with_context(xas_sw_document=self.id)).publish(cfdi)


class UserPreferences(models.Model):
    _inherit = 'res.users'

    def action_open_sw_certificate_setup(self):
        self.ensure_one()
        return self.env['xas.tuerp.certificate.setup.wizard'].action_open()


class CertificateWizard(models.TransientModel):
    _inherit = 'xas.tuerp.certificate.setup.wizard'

    xas_sw_managed = fields.Boolean(compute='_compute_sw_managed')
    provider = fields.Selection(selection=[('swsapien', 'SW Sapien')], default='swsapien')

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(values, provider='swsapien') for values in vals_list])

    def write(self, values):
        if 'provider' in values:
            values = dict(values, provider='swsapien')
        return super().write(values)

    def _compute_sw_managed(self):
        for wizard in self:
            wizard.xas_sw_managed = True

    @api.model
    def default_get(self, field_names):
        values = super().default_get(field_names)
        values['provider'] = 'swsapien'
        return values

    @api.model
    def action_open(self):
        action = super().action_open()
        wizard = self.browse(action['res_id'])
        # Recuperar sólo el emisor del RFC actual, nunca otro RFC histórico.
        issuer = self.env['l10n_mx_cfdi.issuer'].sudo().search([
            ('company_id', '=', self.env.company.id),
            ('vat', '=', (self.env.company.vat or '').strip().upper())], limit=1)
        wizard.write({
            'provider': 'swsapien',
            'sandbox_mode': self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.demo_mode', 'False') == 'True',
            'issuer_name': issuer.name if issuer else self.env.company.name,
            'fiscal_name': (issuer.fiscal_name or issuer.name) if issuer else self.env.company.name,
            'vat': issuer.vat if issuer else self.env.company.vat,
            'zip': issuer.zip if issuer else self.env.company.zip,
            'tax_regime_id': issuer.tax_regime.id if issuer else self.env.company.partner_id.tax_regime.id,
            'certificate_file': issuer.certificate_file if issuer else False,
            'certificate_filename': 'certificado_actual.cer' if issuer and issuer.certificate_file else False,
            'key_file': issuer.key_file if issuer else False,
            'key_filename': 'clave_actual.key' if issuer and issuer.key_file else False,
            'key_password': issuer.key_password if issuer else False,
        })
        return action

    def _service_values(self):
        values = super()._service_values()
        values.update(provider='swsapien', user=False, password=False, pac_token=False)
        return values

    def _check_pac_credentials(self):
        return

    def action_finish(self):
        result = super().action_finish()
        if managed(self.env):
            # Usar el mismo ambiente en el servicio local y el intermediario.
            self.env['ir.config_parameter'].sudo().set_param(
                'xas_sw_cfdi.demo_mode', 'True' if self.sandbox_mode else 'False')
            # El RFC y el CSD ya fueron validados localmente por el asistente.
            try:
                account = self.env['xas.sw.client']._call('provision', self.env.company)
            except UserError:
                # El alta remota puede estar pendiente aunque el CSD local sea
                # válido. No revertir la configuración ni exponer datos SW.
                return {'type': 'ir.actions.client', 'tag': 'display_notification',
                    'params': {'title': 'RFC y CSD configurados', 'type': 'warning',
                        'sticky': True,
                        'message': 'La configuración se guardó. El alta de tu cuenta de timbrado sigue pendiente. '
                            'Vuelve a abrir Mis timbres para reintentar; si continúa, contacta a administración.',
                        'next': result}}
            return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': 'Timbrado configurado', 'type': 'success',
                    'message': 'RFC %s: %s timbres disponibles, %s reservados y %s consumidos. '
                        'El saldo corresponde únicamente a esta base, RFC y ambiente.' % (
                            self.env.company.vat, account.get('balance', 0),
                            account.get('reserved', 0), account.get('consumed', 0)),
                    'sticky': True, 'next': result}}
        return result


class PurchaseWizard(models.TransientModel):
    _name = 'xas.sw.purchase.wizard'
    _description = 'Mis timbres TU ERP'
    xas_company_id = fields.Many2one('res.company', string='Empresa', required=True, default=lambda s: s.env.company)
    xas_rfc = fields.Char(related='xas_company_id.vat', string='RFC')
    xas_plan = fields.Selection(selection='_plans', string='Bolsa a comprar')
    xas_balance = fields.Integer(string='Disponibles', compute='_compute_balance')
    xas_delivery_pending = fields.Integer(string='Pendientes de habilitación', compute='_compute_balance')
    xas_reserved = fields.Integer(string='Reservados', compute='_compute_balance')
    xas_consumed = fields.Integer(string='Consumidos', compute='_compute_balance')
    xas_detail = fields.Text(string='Últimos movimientos', compute='_compute_balance')
    xas_environment = fields.Char(string='Ambiente', compute='_compute_balance')
    xas_enabled = fields.Boolean(compute='_compute_balance')
    xas_can_purchase = fields.Boolean(compute='_compute_balance')
    xas_has_offers = fields.Boolean(compute='_compute_balance')
    xas_multi_company = fields.Boolean(compute='_compute_balance')
    xas_shared_rfc = fields.Boolean(compute='_compute_balance')
    xas_history_html = fields.Html(string='Historial de timbres', compute='_compute_balance', sanitize=True)

    @api.model
    def _plans(self):
        result = self.env['xas.sw.client']._call('offers', self.env.company)
        return [(str(key), '\n'.join(label.rsplit(' · ', 2))) for key, label in result['plans']]

    @api.depends('xas_company_id')
    def _compute_balance(self):
        for wizard in self:
            wizard.xas_balance = wizard.xas_reserved = wizard.xas_consumed = wizard.xas_delivery_pending = 0
            wizard.xas_enabled = managed(self.env)
            wizard.xas_can_purchase = False
            wizard.xas_multi_company = len(self.env.user.company_ids) > 1
            rfc = (wizard.xas_company_id.vat or '').strip().upper()
            wizard.xas_shared_rfc = bool(rfc) and len(self.env.user.company_ids.filtered(
                lambda company: (company.vat or '').strip().upper() == rfc)) > 1
            offers = self.env['xas.sw.client']._call('offers', wizard.xas_company_id)
            wizard.xas_has_offers = bool(offers['plans'])
            wizard.xas_environment = 'Pruebas' if offers['environment'] == 'test' else 'Producción'
            wizard.xas_detail = 'Configura el RFC de la empresa y habilita el servicio central SW.'
            wizard.xas_history_html = Markup('<div class="xas_sw_empty"><i class="fa fa-history"/> '
                'Aquí verás tus compras acreditadas, reservas y timbres consumidos cuando actives el servicio.</div>')
            if not managed(self.env) or not wizard.xas_company_id.vat:
                continue
            result = self.env['xas.sw.client']._call('catalogue', wizard.xas_company_id)
            wizard.xas_balance, wizard.xas_reserved, wizard.xas_consumed = result['balance'], result['reserved'], result['consumed']
            wizard.xas_delivery_pending = result.get('delivery_pending',0)
            wizard.xas_environment = 'Pruebas' if result['environment'] == 'test' else 'Producción'
            wizard.xas_can_purchase = bool(result['plans']) and not result['blocked']
            wizard.xas_detail = ('SALDO BLOQUEADO: revisión de pago.\n' if result['blocked'] else '') + '\n'.join(
                '%s · %s · %s timbres · %s · %s' % (r['date'], r['kind'], r['quantity'], r['reference'], r['uuid']) for r in result['history'])
            rows = Markup('').join(Markup('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>') % (
                escape(r['date']), escape(r['kind']), escape(str(r['quantity'])),
                escape(r['uuid'] or r['reference'] or '—')) for r in result['history'])
            warning = Markup('<div class="alert alert-warning">Tu saldo está en revisión por un pago. Contacta a administración.</div>') if result['blocked'] else Markup('')
            wizard.xas_history_html = warning + (Markup('<div class="table-responsive"><table class="table table-hover mb-0">'
                '<thead><tr><th>Fecha (UTC)</th><th>Operación</th><th>Timbres</th><th>Referencia / UUID</th></tr></thead>'
                '<tbody>%s</tbody></table></div>') % rows if rows else Markup(
                    '<div class="xas_sw_empty"><i class="fa fa-history"/> Aún no hay movimientos. '
                    'Tus compras acreditadas y consumos aparecerán aquí.</div>'))

    def action_purchase(self):
        self.ensure_one()
        if not self.xas_plan:
            raise UserError('Selecciona una bolsa.')
        return self.env['xas.sw.client']._call('purchase', self.xas_company_id, plan_id=int(self.xas_plan))

    @api.model
    def purchase_progress(self, company_id):
        company = self.env['res.company'].browse(company_id).exists()
        if not company:
            raise AccessError('Selecciona una empresa autorizada.')
        result = self.env['xas.sw.client']._call('catalogue', company)
        return {key: result.get(key, 0) for key in (
            'balance', 'reserved', 'consumed', 'delivery_pending', 'payment_pending', 'environment')}
