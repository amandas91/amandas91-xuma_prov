"""Pruebas explícitas: CSD local o factura ficticia en la base aislada."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from cryptography import x509
from odoo import api, fields, models, Command
from odoo.exceptions import AccessError, UserError
from odoo.addons.l10n_mx_cfdi.services.cfdi_normalize import decode_binary_field

DEMO_DB = 'xas-tour-preview'
DEMO_RFC = 'EKU9003173C9'


def check_demo(env):
    if (env.cr.dbname != DEMO_DB or
            env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.is_tour_sandbox') != 'True'):
        raise AccessError('Esta factura de prueba sólo puede utilizarse en la base aislada xas-tour-preview.')


class DemoSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    xas_sw_demo_mode = fields.Boolean(string='Timbrar en demo',
        config_parameter='xas_sw_cfdi.demo_mode',
        help='Envía los nuevos CFDI a SW de pruebas desde esta base, sin validez fiscal ni consumo de timbres productivos.')

    def action_sw_demo_test(self):
        raise AccessError('El acceso a la base de tours está reservado a administración.')

    def action_sw_validate_own_csd(self):
        return self.env['account.move']._validate_sw_own_csd(self.env.company)


class DemoPurchase(models.TransientModel):
    _inherit = 'xas.sw.purchase.wizard'

    def action_sw_demo_test(self):
        self.ensure_one()
        raise AccessError('El acceso a la base de tours está reservado a administración.')

    def action_sw_validate_own_csd(self):
        self.ensure_one()
        return self.env['account.move']._validate_sw_own_csd(self.xas_company_id)


class DemoInvoice(models.Model):
    _inherit = 'account.move'

    xas_sw_demo_mode = fields.Boolean(compute='_compute_sw_demo_mode')
    xas_sw_test_funding = fields.Selection([
        ('stamps', 'Timbres de prueba'), ('credits', 'Créditos de aplicaciones de prueba')],
        default='stamps', required=True, copy=False, string='Recurso para timbrado de prueba',
        help='Elija el saldo de pruebas que desea descontar. Antes del envío se le solicitará confirmar la cantidad. Nunca utiliza saldo productivo.')
    xas_sw_test_credit_choice = fields.Boolean(compute='_compute_sw_demo_mode')

    def _compute_sw_demo_mode(self):
        enabled = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.demo_mode', 'False') == 'True'
        for invoice in self:
            invoice.xas_sw_demo_mode = enabled
            invoice.xas_sw_test_credit_choice = enabled and 'xas.app.credit.confirm' in self.env

    xas_sw_demo = fields.Boolean(string='Prueba SW sin validez fiscal', readonly=True, copy=False)
    xas_sw_demo_origin = fields.Char(string='Origen de la prueba', readonly=True, copy=False, groups='base.group_system')

    def action_sw_open_demo(self):
        self.ensure_one()
        self.check_access('read')
        raise AccessError('El acceso a la base de tours está reservado a administración.')

    def action_sw_validate_own_csd(self):
        self.ensure_one()
        self.check_access('read')
        return self._validate_sw_own_csd(self.company_id)

    @api.model
    def _validate_sw_own_csd(self, company):
        if (self.env.user.share or company.id not in self.env.companies.ids or not
                (self.env.user.has_group('account.group_account_invoice') or self.env.user.has_group('base.group_system'))):
            raise AccessError('Selecciona una empresa autorizada con permisos de facturación.')
        issuer = self.env['l10n_mx_cfdi.issuer'].sudo().search([('company_id', '=', company.id), ('vat', '=', company.vat)], limit=1)
        if not issuer or not issuer.service_id:
            raise UserError('Configura primero el CSD de esta empresa en el asistente de timbrado.')
        issuer.service_id.validate_csd(issuer)  # Local: no registra ni envía llaves al PAC.
        cert = x509.load_der_x509_certificate(decode_binary_field(issuer.certificate_file))
        now = datetime.now(timezone.utc)
        if not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
            raise UserError('El CSD está fuera de su periodo de vigencia.')
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': 'CSD validado localmente', 'type': 'success', 'sticky': True,
            'message': 'La llave, contraseña, RFC y vigencia son correctos. No se emitió un CFDI, no se consultó la LCO del SAT y no se consumieron timbres.'}}

    @api.model
    def _prepare_sw_demo_invoice(self, origin):
        check_demo(self.env)
        company = self.env.company
        issuer = self.env['l10n_mx_cfdi.issuer'].search([('company_id', '=', company.id), ('vat', '=', DEMO_RFC), ('registered', '=', True)], limit=1)
        if (not issuer or company.vat != DEMO_RFC or not issuer.service_id.sandbox_mode
                or issuer.service_id.provider != 'swsapien'):
            raise UserError('Administración debe preparar el CSD público de SW, RFC EKU9003173C9 y servicio sandbox en la demo.')
        if self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.enabled') != 'True':
            raise UserError('Administración debe habilitar el intermediario en la demo aislada.')
        issuer.service_id.validate_csd(issuer)
        invoice = self.search([('xas_sw_demo', '=', True), ('xas_sw_demo_origin', '=', origin),
                               ('state', 'in', ('draft', 'posted')), ('cfdi_posted', '=', False)], limit=1)
        if invoice:
            if invoice.state == 'draft':
                invoice.invoice_date = fields.Date.context_today(self)
            return invoice
        def sat(model, code):
            rec = self.env[model].search([('code', '=', code)], limit=1)
            if not rec:
                raise UserError('Falta el dato SAT %s en %s de la demo.' % (code, model))
            return rec.id
        fiscal = sat('l10n_mx_catalogs.c_regimen_fiscal', '601')
        use = sat('l10n_mx_catalogs.c_uso_cfdi', 'G03')
        issuer.tax_regime = fiscal
        partner = self.env['res.partner'].create({'name': 'ESCUELA KEMPER URGATE', 'vat': DEMO_RFC,
            'zip': '42501', 'country_id': self.env.ref('base.mx').id, 'tax_regime': fiscal, 'cfdi_use_id': use})
        product = self.env['product.product'].create({'name': 'PRUEBA SW · SIN VALIDEZ FISCAL', 'type': 'service',
            'list_price': 1, 'taxes_id': [Command.clear()],
            'l10n_mx_cfdi_product_code_id': sat('l10n_mx_catalogs.c_clave_prod_serv', '01010101'),
            'l10n_mx_cfdi_product_measurement_unit_id': sat('l10n_mx_catalogs.c_clave_unidad', 'H87')})
        journal = self.env['account.journal'].search([('type', '=', 'sale'), ('company_id', '=', company.id)], limit=1)
        if not journal:
            raise UserError('Configura un diario de ventas en la demo.')
        company.l10n_mx_cfdi_enabled = True
        company.l10n_mx_cfdi_auto = False
        mxn = self.env.ref('base.MXN')
        mxn.active = True
        invoice = self.create({'move_type': 'out_invoice', 'company_id': company.id, 'journal_id': journal.id,
            'partner_id': partner.id, 'receiver_id': partner.id, 'issuer_id': issuer.id,
            'currency_id': mxn.id, 'invoice_date': fields.Date.context_today(self), 'cfdi_required': True,
            'cfdi_use_id': use, 'payment_method_id': sat('l10n_mx_catalogs.c_metodo_pago', 'PUE'),
            'payment_form_id': sat('l10n_mx_catalogs.c_forma_pago', '01'),
            'xas_sw_demo': True, 'xas_sw_demo_origin': origin,
            'ref': 'PRUEBA SW SIN VALIDEZ FISCAL · NO COBRAR',
            'narration': 'Factura ficticia para comprobar SW sandbox. Confirma y después pulsa Timbrar prueba SW. No envíes ni cobres esta factura.',
            'invoice_line_ids': [Command.create({'product_id': product.id, 'name': product.name, 'quantity': 1,
                                                'price_unit': 1, 'tax_ids': [Command.clear()]})]})
        invoice._validate_invoice_cfdi_required_fields()
        return invoice

    def _check_sw_demo_stamp(self):
        check_demo(self.env)
        if (not self.xas_sw_demo or self.issuer_id.vat != DEMO_RFC or
                not self.issuer_id.service_id.sandbox_mode or self.issuer_id.service_id.provider != 'swsapien'):
            raise AccessError('Esta prueba sólo admite el CSD público y el servicio SW sandbox de la demo.')

    def action_sw_demo_stamp(self):
        self.ensure_one()
        self.check_access('write')
        self._check_sw_demo_stamp()
        if self.state != 'posted' or self.cfdi_posted:
            raise UserError('Confirma primero la factura ficticia. Si ya se timbró, abre otra prueba desde administración o tu base cliente.')
        self.create_invoice_cfdi()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def create_invoice_cfdi(self):
        if self.xas_sw_demo:
            self._check_sw_demo_stamp()
        return super().create_invoice_cfdi()

    def _gather_invoice_cfdi_data(self):
        cfdi = super()._gather_invoice_cfdi_data()
        if self.xas_sw_demo:
            self._check_sw_demo_stamp()
            # La factura de prueba se prepara en MXN, sin alterar la moneda de
            # la empresa de recorridos ni sus asientos preexistentes.
            cfdi['Moneda'] = self.currency_id.name
            # La demo usa CP 42501: Fecha es hora local de expedición, no UTC
            # ni la zona opcional del usuario revisor. Se fija antes de firmar.
            cfdi['Fecha'] = datetime.now(ZoneInfo('America/Mexico_City')).replace(tzinfo=None)
        return cfdi
