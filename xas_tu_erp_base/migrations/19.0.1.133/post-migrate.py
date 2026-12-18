from odoo import SUPERUSER_ID, api
from odoo.addons.xas_tu_erp_base.hooks import _archive_default_card_methods


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    _archive_default_card_methods(env)
