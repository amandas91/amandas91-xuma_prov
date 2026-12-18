# Coder: Giovany Villarreal (giv@analytica.space)
import re
from odoo import api, SUPERUSER_ID
from odoo.tools import html2plaintext


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    channel = env.ref('xas_tu_erp_administrator.channel_general_support')
    notices = env['mail.message'].search([('model', '=', 'discuss.channel'), ('res_id', '=', channel.id)])
    for message in notices:
        if not html2plaintext(message.body or '').strip().startswith('Nuevo ticket de soporte'):
            continue
        match = re.search(r'data-oe-id="(\d+)"', message.body or '')
        ticket = env['xas.tuerp.support.request'].browse(int(match.group(1))).exists() if match else env['xas.tuerp.support.request']
        if ticket and not ticket.xas_channel_notice_id:
            ticket.write({'xas_channel_notice_id': message.id})
            ticket._refresh_channel_notice()
