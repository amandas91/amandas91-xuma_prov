import re
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    central = env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
    if cr.dbname != central:
        return
    for entry in env['xas.app.credit.ledger'].search([('message_id', '!=', False)]):
        message = entry.message_id
        if message.model == entry.wallet_id._name and message.res_id == entry.wallet_id.id and 'Incorporado al chatter al habilitar el historial.' in str(message.body):
            body = re.sub(r'<p><em>Movimiento histórico.*?</em></p>', '<p><em>Movimiento histórico. Incorporado al chatter al habilitar el historial.</em></p>', str(message.body))
            message.write({'body': body, 'date': entry.create_date})
