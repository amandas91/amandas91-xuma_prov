from odoo import api, SUPERUSER_ID

def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    params = env['ir.config_parameter'].sudo()
    if params.get_param('xas_sw_cfdi.demo_mode') is None:
        sandbox = bool(env['l10n_mx_cfdi.cfdi_service'].search_count([('sandbox_mode', '=', True)]))
        params.set_param('xas_sw_cfdi.demo_mode', str(sandbox))
