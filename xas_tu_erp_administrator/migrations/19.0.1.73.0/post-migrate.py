# Coder: Giovany Villarreal (giv@analytica.space)
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['xas.tuerp.support.request'].search([
        ('xas_channel_notice_id', '!=', False),
    ])._refresh_channel_notice()
