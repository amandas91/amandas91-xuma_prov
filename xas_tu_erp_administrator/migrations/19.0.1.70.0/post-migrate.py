# Coder: Giovany Villarreal (giv@analytica.space)
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['xas.tuerp.support.request']._migrate_legacy_ai_tickets()
