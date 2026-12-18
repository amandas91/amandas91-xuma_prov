from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    instances = env['xas.tuerp.customer.instance'].search([
        ('state', '=', 'active'),
        ('active', '=', True),
    ])
    instances._sync_registered_user_name()
