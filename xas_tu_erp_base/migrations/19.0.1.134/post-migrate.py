from odoo import SUPERUSER_ID, api
from odoo.addons.xas_tu_erp_base.hooks import _configure_mexican_company_defaults


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    _configure_mexican_company_defaults(env, existing=True)
