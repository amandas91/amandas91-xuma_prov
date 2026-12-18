"""One-operation quotes. No standing credit authorization is accepted."""
import secrets
from datetime import timedelta
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class Quote(models.Model):
    _name = 'xas.app.credit.quote'
    _inherit = 'xas.sw.protected'
    _description = 'Confirmación por operación de créditos'
    token = fields.Char(required=True, index=True, copy=False, groups='base.group_system')
    database = fields.Char(required=True)
    rfc = fields.Char(string='Identidad adicional')
    tariff_id = fields.Many2one('xas.app.credit.tariff', required=True, ondelete='restrict')
    quantity = fields.Integer(required=True, default=1)
    environment = fields.Selection([('test', 'Pruebas'), ('production', 'Producción')], required=True)
    reference = fields.Char(required=True)
    units = fields.Integer(required=True)
    expires = fields.Datetime(required=True)
    used = fields.Boolean(readonly=True)
    use_id = fields.Many2one('xas.app.credit.use', readonly=True, ondelete='restrict')
    actor = fields.Char()
    company = fields.Char()
    _positive = models.Constraint('CHECK(quantity > 0 AND units > 0)', 'La cantidad y el costo deben ser positivos.')
    _token_unique = models.Constraint('UNIQUE(token)', 'La confirmación ya existe.')

    @api.model
    def _request(self, database, environment, action, reference, actor='', company='', quantity=1, identity=''):
        wallet = self.env['xas.app.credit.wallet']._locked(database, environment)
        tariff = self.env['xas.app.credit.tariff'].search([('code', '=', action)], limit=1)
        if not reference or isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise UserError('Indique una referencia estable y una cantidad entera positiva.')
        if not tariff:
            raise UserError('La tarifa de esta funcionalidad no está disponible.')
        units = tariff.units * quantity
        if wallet.blocked or wallet.balance < units:
            raise UserError('No hay créditos disponibles suficientes para esta operación.')
        quote = self._create_internal({'token': secrets.token_urlsafe(32), 'database': database,
            'environment': environment, 'rfc': identity, 'tariff_id': tariff.id, 'reference': reference,
            'quantity': quantity, 'units': units, 'expires': fields.Datetime.now() + timedelta(minutes=10), 'actor': actor, 'company': company})
        return {'token': quote.token, 'key': reference, 'units': units, 'quantity': quantity, 'action': tariff.name}

    def _matches(self, database, environment, action, reference, units, identity=''):
        self.ensure_one()
        return (not self.used and self.database == database and self.environment == environment
                and self.tariff_id.active and self.tariff_id.code == action and self.reference == reference
                and self.units == units and (self.rfc or '') == identity
                and self.expires > fields.Datetime.now())

    def _valid_for(self, wallet, key, units):
        return self._matches(wallet.xas_database, wallet.xas_environment, 'cfdi.stamp', key, units, wallet.xas_rfc)


class Confirmation(models.TransientModel):
    _name = 'xas.app.credit.confirm'
    _description = 'Confirmar consumo de créditos'
    token = fields.Char(readonly=True)
    funding = fields.Selection([('stamps', 'Timbres de la bolsa'), ('credits', 'Créditos de aplicaciones')],
        required=True, default='credits', readonly=True, string='Recurso a utilizar')
    test_funding_selected = fields.Boolean(readonly=True)
    stamp_quantity = fields.Integer(default=1, readonly=True, string='Timbres a utilizar')
    stamp_available = fields.Integer(readonly=True, string='Timbres disponibles al consultar')
    reference = fields.Char(required=True, readonly=True, string='Operación')
    units = fields.Integer(required=True, readonly=True, string='Créditos a consumir')
    action_name = fields.Char(readonly=True, string='Acción')
    company_id = fields.Many2one('res.company', required=True, readonly=True, string='Empresa')

    def action_confirm(self):
        self.ensure_one()
        if self.env.user.share or self.company_id not in self.env.companies:
            raise AccessError('Seleccione una empresa autorizada.')
        model, sep, identifier = self.reference.partition(':')
        if not sep or model not in ('account.move', 'account.payment') or not identifier.isdigit():
            raise UserError('Esta operación debe iniciarse desde su factura o complemento de pago.')
        record = self.env[model].browse(int(identifier)).exists()
        record.check_access('write')
        if not record or record.company_id != self.company_id:
            raise AccessError('La operación no corresponde a la empresa seleccionada.')
        # Package consent never authorizes credits. If another operation exhausts
        # the package, the broker must issue a fresh, priced credit confirmation.
        context = ({'xas_stamp_package_confirmed': True} if self.funding == 'stamps'
                   else {'xas_credit_confirmation': self.token})
        if self.funding == 'credits' and not self.token:
            raise UserError('Consulte y confirme el costo de esta operación antes de utilizar créditos.')
        result = record.with_context(**context).action_generate_cfdi()
        if result:
            return result
        return {'type': 'ir.actions.act_window', 'name': record.display_name,
            'res_model': record._name, 'res_id': record.id, 'views': [(False, 'form')],
            'view_mode': 'form', 'target': 'current'}
