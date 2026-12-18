from odoo.addons.xas_tu_erp_base.hooks import (
    _archive_default_card_methods,
    _configure_mxn_currency,
)


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    _archive_default_card_methods(env)
    _configure_mxn_currency(env)
