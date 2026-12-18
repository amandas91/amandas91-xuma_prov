from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    central = env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
    if cr.dbname == central:
        env['xas.app.credit.ledger'].search([('message_id', '=', False)], order='id')._post_wallet_message(historical=True)
