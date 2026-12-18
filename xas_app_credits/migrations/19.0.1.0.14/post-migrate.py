from odoo import api, SUPERUSER_ID
from odoo.addons.xas_app_credits.models.usage_notes import format_usage_notes


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    central = env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
    if cr.dbname != central:
        return
    for tariff in env['xas.app.credit.tariff'].with_context(active_test=False).search([]):
        if tariff.usage_notes:
            tariff.write({'usage_notes': format_usage_notes(tariff.usage_notes)})
