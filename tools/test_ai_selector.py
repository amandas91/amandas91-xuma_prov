# Coder: Giovany Villarreal (giv@analytica.space)
# Ejecutar exclusivamente sobre la copia aislada.
from unittest.mock import Mock, patch
from odoo.exceptions import UserError
assert env.cr.dbname == 'xas_selector_test_admin'
params = env['ir.config_parameter'].sudo()
previous = params.get_param('xas_as_ai_agent.model')
settings = env['res.config.settings'].create({'xas_ai_key': 'fake-test-key',
    'xas_ai_model': previous or 'obsolete', 'xas_ai_limit': 10})
response = Mock(status_code=200)
response.json.return_value = {'data': [{'id': 'openai/gpt-oss-20b'}, {'id': 'qwen/test'}, {'id': 'openai/gpt-oss-20b'}]}
with patch('odoo.addons.xas_as_ai_agent.models.agent.requests.get', return_value=response):
    settings.action_refresh_ai_models()
catalog = env['xas.ai.provider.model']
assert catalog.search_count([('name', '=', 'openai/gpt-oss-20b')]) == 1
assert params.get_param('xas_as_ai_agent.model') == previous
settings.xas_ai_model_id = catalog.search([('name', '=', 'openai/gpt-oss-20b')], limit=1)
settings.set_values()
assert params.get_param('xas_as_ai_agent.model') == 'openai/gpt-oss-20b'
assert settings.get_values()['xas_ai_model_id'] == settings.xas_ai_model_id.id
response.json.return_value = {'data': [{'id': 'qwen/test'}]}
with patch('odoo.addons.xas_as_ai_agent.models.agent.requests.get', return_value=response):
    settings.action_refresh_ai_models()
assert not catalog.with_context(active_test=False).search([('name', '=', 'openai/gpt-oss-20b')]).active
response.status_code = 401
with patch('odoo.addons.xas_as_ai_agent.models.agent.requests.get', return_value=response):
    try:
        settings.action_refresh_ai_models()
        raise AssertionError('Clave inválida aceptada')
    except UserError:
        pass
env.cr.rollback()
print('SELECTOR_TESTS_OK')
