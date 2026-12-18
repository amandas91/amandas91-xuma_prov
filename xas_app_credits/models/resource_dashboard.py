"""Read-only resource summary scoped to the current database and company."""
from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import AccessError
from odoo.modules.registry import Registry
from odoo.addons.xas_sw_cfdi.models.common import normalize_rfc


def resource_card(key, title, balance, reserved, consumed, **extra):
    amounts = [max(0, int(value or 0)) for value in (balance, reserved, consumed)]
    return dict(key=key, title=title, available=amounts[0], reserved=amounts[1],
                consumed=amounts[2], total=sum(amounts), **extra)


class Users(models.Model):
    _inherit = 'res.users'

    @api.model
    def get_resource_dashboard(self):
        # No database, user, RFC or company identifiers are accepted from RPC.
        if self.env.user.share or not self.env.user.has_group('base.group_user'):
            raise AccessError('Este resumen está disponible para usuarios internos de la base.')
        database = self.env.cr.dbname
        company = self.env.company
        params = self.env['ir.config_parameter'].sudo()
        central_db = params.get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        try:
            rfc = normalize_rfc(company.vat)
        except ValueError:
            rfc = ''
        with Registry(central_db).cursor() as cr:
            central = api.Environment(cr, SUPERUSER_ID, {})
            broker = central['xas.sw.broker'].with_context(
                xas_sw_force_test=params.get_param('xas_sw_cfdi.demo_mode', 'False') == 'True')
            broker._check_database(database)
            environment = broker._environment()
            wallet = central['xas.app.credit.wallet'].search([
                ('database', '=', database), ('environment', '=', environment)], limit=1)
            stamps = central['xas.sw.wallet'].search([
                ('xas_database', '=', database), ('xas_rfc', '=', rfc),
                ('xas_environment', '=', environment)], limit=1) if rfc else central['xas.sw.wallet']
            cards = [
                resource_card('credits', 'Créditos de aplicaciones', wallet.balance,
                    wallet.reserved, wallet.consumed, scope='Compartidos por la base', blocked=bool(wallet.blocked)),
                resource_card('stamps', 'Timbres de facturación', stamps.xas_balance,
                    stamps.xas_reserved, stamps.xas_consumed, scope=company.name,
                    blocked=bool(stamps.xas_blocked), needs_rfc=not bool(rfc)),
            ]
            # This route never creates wallets, reconciles payments or calls a PAC.
            return {'cards': cards, 'environment': 'Pruebas' if environment == 'test' else 'Producción',
                    'updated_at': fields.Datetime.to_string(fields.Datetime.now())}
