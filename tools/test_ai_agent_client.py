# Coder: Giovany Villarreal (giv@analytica.space)
# Prueba de integración entre dos copias aisladas, sin consultar producción.
from odoo import api, SUPERUSER_ID
from odoo.modules.registry import Registry
assert env.cr.dbname == 'xas_native_support_test_client_20261002'
env['ir.config_parameter'].sudo().set_param('xas_tu_erp_base.admin_db', 'xas_native_support_test_admin_20261002')
with Registry('xas_native_support_test_admin_20261002').cursor() as cursor:
    central = api.Environment(cursor, SUPERUSER_ID, {})
    instance = central['xas.tuerp.customer.instance'].search([('xas_database_name', '=', 'don-gio')], limit=1)
    instance.write({'xas_database_name': env.cr.dbname})
    cursor.commit()
wizard = env['xas.tuerp.support.request.wizard']
assert wizard.get_chat_options()['ai_enabled']
ticket = wizard.submit_from_chat({'subject': 'Integración de prueba', 'description': 'Mensaje de prueba sin acceso'})
result = env['xas.ai.agent'].tickets()
assert any(row['id'] == ticket['id'] for row in result)
env['xas.ai.agent'].send_message(ticket['id'], 'Mensaje de integración')
result = env['xas.ai.agent'].tickets()
assert any(row['messages'] for row in result if row['id'] == ticket['id'])
links = env['ir.qweb']._generate_asset_links('web.assets_web', css=True, js=True)
assert links
env.cr.rollback()
print('AI_AGENT_CLIENT_AND_ASSETS_OK')
