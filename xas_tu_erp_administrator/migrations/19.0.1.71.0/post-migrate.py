# Coder: Giovany Villarreal (giv@analytica.space)
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'xas_support_migration': True})
    for ticket in env['xas.tuerp.support.request'].search([('xas_initial_message_id', '=', False)]):
        ticket._ensure_initial_message()
