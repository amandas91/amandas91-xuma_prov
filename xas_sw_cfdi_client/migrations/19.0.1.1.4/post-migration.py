from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['l10n_mx_cfdi.cfdi_service']._sw_normalize_providers()
