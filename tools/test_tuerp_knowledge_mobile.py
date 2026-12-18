# Coder: Giovany Villarreal (giv@analytica.space)
# Ejecutar con odoo-bin shell exclusivamente en una copia de prueba.
from unittest.mock import patch
from odoo.addons.xas_as_ai_agent.models.agent import _customer_brand

assert env.cr.dbname.startswith('xas_knowledge_test_')
agent = env['xas.ai.agent']
Source = env['xas.ai.source']
params = env['ir.config_parameter'].sudo()
params.set_param('xas_as_ai_agent.documentation_version', '19.0')
params.set_param('xas_as_ai_agent.groq_api_key', 'test-not-a-real-key')
params.set_param('xas_as_ai_agent.daily_limit', '100')
source = Source.create({'name': 'Cómo hago una carta porte de pruebaunica',
    'xas_question': '¿Cómo hago una carta porte de pruebaunica?',
    'xas_content': 'En TU ERP abre la función Carta Porte validada por el consultor.',
    'xas_kind': '0_tuerp', 'xas_documentation_version': '19.0'})
source._review('approved')
with patch.object(type(agent), '_complete', side_effect=AssertionError('No debe reclasificar la misma intención')):
    assert source in agent._matching_knowledge('¿Cómo creo una carta porte de pruebaunica?')
assert 'odoo' not in _customer_brand('Odoo 19 https://www.odoo.com/manual').lower()
assert 'http' not in _customer_brand('Odoo 19 https://www.odoo.com/manual').lower()
source.xas_documentation_version = '20.0'
assert source.xas_state == 'pending'
source._review('approved')
with patch.object(type(agent), '_complete', return_value='{"ids": []}'):
    assert source not in agent._matching_knowledge('¿Cómo creo una carta porte de pruebaunica?')
# Las preguntas equivalentes sin respuesta crean una única investigación pendiente.
with patch.object(type(agent), '_matching_knowledge', return_value=[]):
    for question in ['¿Cómo hago una carta porte de pruebapendiente?',
                     '¿Cómo creo una carta porte de pruebapendiente?']:
        agent._answer('test-client', 'test-intent', question, False)
assert Source.search_count([('xas_requester_login', '=', 'test-intent')]) == 1
attachments = env['ir.attachment'].create({'name': 'Manual TU ERP prueba',
    'type': 'binary', 'datas': 'VFUgRVJQ'})
source.xas_documentation_attachment_ids = [(6, 0, attachments.ids)]
assert source.xas_state == 'pending'
assert env['res.config.settings'].default_get(['xas_ai_documentation_version'])['xas_ai_documentation_version'] == '19.0'
links = env['ir.qweb']._generate_asset_links('web.assets_web', css=True, js=True)
assert links
env.cr.rollback()
print('KNOWLEDGE_INTENT_VERSION_REVIEW_AND_ASSETS_OK')
