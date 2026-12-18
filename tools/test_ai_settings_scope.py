"""La configuración IA es central; los servicios de ayuda siguen instalados."""
from lxml import etree
assert env.cr.dbname in ('ADMIN_TU_ERP', 'don-gio', 'tiendilex', 'xas-tour-preview')
arch = etree.fromstring(env['res.config.settings'].get_view(view_type='form')['arch'])
central = env.cr.dbname == env['ir.config_parameter'].sudo().get_param(
    'xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP')
assert bool(arch.xpath("//app[@name='xas_as_ai_agent']")) is central
assert arch.xpath("//app[@name='xas_sw_cfdi']"), 'No retirar otros ajustes'
assert 'xas.ai.agent' in env and callable(env['xas.ai.agent']._central_call)
env.cr.rollback()
print('AI_SETTINGS_CENTRAL_ONLY_HELP_SERVICE_RETAINED_OK', env.cr.dbname)
