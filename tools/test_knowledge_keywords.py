# Coder: Giovany Villarreal (giv@analytica.space)
from unittest.mock import patch
from odoo.exceptions import UserError
assert env.cr.dbname.startswith('xas_keywords_test_')
agent=env['xas.ai.agent']; Source=env['xas.ai.source']
assert agent._tokens('Hola, buenos días, necesito saber cómo timbrar una factura por favor gracias')=={'timbrar','factura'}
with patch.object(type(agent),'_complete',return_value='{"keywords":["hola","saber","timbrar factura","CFDI","facturación electrónica","gracias"]}'):
    terms=agent._suggest_keywords('Hola, necesito saber cómo timbrar una factura','Revisa la factura electrónica CFDI.')
    assert 'hola' not in terms and 'saber' not in terms and 'gracias' not in terms
    assert 'factura' in terms and 'cfdi' in terms
source=Source.create({'name':'Timbrado manual','xas_question':'Hola, cómo timbrar una factura',
    'xas_content':'Quiero una propuesta revisada.','xas_keywords':'hola saber factura'})
with patch.object(type(agent),'_suggest_keywords',return_value='factura, timbrado, cfdi'):
    source.action_evaluate_keywords()
assert source.xas_keywords=='factura, timbrado, cfdi' and source.xas_state=='pending'
source.action_generate_proposal()
assert source.xas_research_state=='queued' and source.xas_origin=='manual'
env['ir.config_parameter'].sudo().set_param('xas_tu_erp_base.admin_db',env.cr.dbname)
Source.search([('xas_research_state','=','queued'),('id','!=',source.id)]).write({'xas_research_state':'failed'})
with patch.object(type(agent),'_research',return_value=('Pasos propuestos para timbrar la factura.','Evidencia interna')), patch.object(type(agent),'_suggest_keywords',return_value='factura, timbrado, cfdi'):
    Source._cron_research()
assert source.xas_content.startswith('Pasos propuestos') and source.xas_state=='pending' and source.xas_research_state=='done'
# Si falla la evaluación de términos, no se pierde una solución ya investigada.
source.action_generate_proposal()
with patch.object(type(agent),'_research',return_value=('Otra solución investigada.','Evidencia interna')), patch.object(type(agent),'_suggest_keywords',side_effect=UserError('Proveedor ocupado')):
    Source._cron_research()
assert source.xas_content=='Otra solución investigada.' and source.xas_research_state=='done'
assert 'hola' not in source.xas_keywords and 'saber' not in source.xas_keywords
assert source.xas_research_error
# Todas las llamadas al proveedor reciben el contexto funcional mexicano.
env['ir.config_parameter'].sudo().set_param('xas_as_ai_agent.groq_api_key','test-key')
from unittest.mock import Mock
response=Mock(); response.json.return_value={'choices':[{'message':{'content':'Respuesta de prueba'}}]}
with patch('odoo.addons.xas_as_ai_agent.models.agent.requests.post',return_value=response) as provider:
    agent._complete('Tarea de prueba','Consulta ficticia')
    prompt=provider.call_args.kwargs['json']['messages'][0]['content']
    assert 'México' in prompt and 'SAT' in prompt and 'CFDI' in prompt
    assert 'Tarea de prueba' in prompt
env.cr.rollback()
print('KNOWLEDGE_KEYWORDS_AND_MANUAL_PROPOSAL_OK')
