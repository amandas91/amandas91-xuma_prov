from odoo import api, SUPERUSER_ID
from odoo.tools import html2plaintext
from odoo.addons.xas_app_credits.models.usage_notes import DEFAULT_USAGE_NOTES, PREVIOUS_EXAMPLE_USAGE_NOTES


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    central = env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
    if cr.dbname != central:
        return
    previous = ' '.join(html2plaintext(PREVIOUS_EXAMPLE_USAGE_NOTES).split())
    for tariff in env['xas.app.credit.tariff'].with_context(active_test=False).search([]):
        if ' '.join(html2plaintext(tariff.usage_notes or '').split()) == previous:
            tariff.write({'usage_notes': DEFAULT_USAGE_NOTES})
