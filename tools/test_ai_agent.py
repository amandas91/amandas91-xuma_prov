# Coder: Giovany Villarreal (giv@analytica.space)
# Ejecutar sólo mediante odoo-bin shell en la copia aislada de administración.
from unittest.mock import patch, Mock
from odoo.exceptions import UserError, ValidationError

assert env.cr.dbname.startswith(('xas_native_support_test_admin_', 'xas_knowledge_test_'))
agent = env['xas.ai.agent']
params = env['ir.config_parameter'].sudo()
params.set_param('xas_as_ai_agent.groq_api_key', 'test-not-a-real-key')
params.set_param('xas_as_ai_agent.daily_limit', '1')
source = env['xas.ai.source'].create({'name': 'Manual propio', 'xas_kind': '2_other',
    'xas_url': 'https://manual.example.org/compras', 'xas_keywords': 'pruebaexterna',
    'xas_content': 'Abre Compras y registra una solicitud.'})
try:
    with env.cr.savepoint():
        source.xas_url = 'javascript:alert(1)'
        raise AssertionError('Se admitió enlace inseguro')
except ValidationError:
    pass
source.action_approve()
response = Mock()
response.json.side_effect = [
    {'choices': [{'message': {'content': '{"ids": [%s]}' % source.id}}]},
    {'choices': [{'message': {'content': 'Abre TU ERP 19.'}}]},
]
with patch('odoo.addons.xas_as_ai_agent.models.agent.requests.post', return_value=response) as provider:
    answer = agent._answer('don-gio', 'test-provider@example.invalid', 'pruebaexterna', False)
    assert answer['sources'] == []
    assert answer['answer'] == 'Abre TU ERP.'
    assert provider.call_count == 2
    assert provider.call_args_list[0].kwargs['json']['response_format'] == {'type': 'json_object'}
    assert 'max_tokens' in provider.call_args.kwargs['json']
    try:
        agent._answer('don-gio', 'test-provider@example.invalid', 'pruebaexterna', False)
        raise AssertionError('La cuota no se aplicó')
    except UserError:
        pass
    assert provider.call_count == 2
env.cr.rollback()
print('AI_AGENT_PROVIDER_AND_BRANDING_OK')
