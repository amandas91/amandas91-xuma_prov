# Coder: Giovany Villarreal (giv@analytica.space)
# Prueba ORM con proveedor simulado, exclusivamente en una copia aislada.
import json
from unittest.mock import patch
from odoo.exceptions import AccessError, UserError
from odoo.addons.xas_as_ai_agent.models.agent import _customer_brand
assert env.cr.dbname.startswith(('xas_knowledge_test_', 'xas_keywords_test_'))
Source = env['xas.ai.source']
Agent = env['xas.ai.agent']
params = env['ir.config_parameter'].sudo()
params.set_param('xas_as_ai_agent.groq_api_key', 'test-key')
params.set_param('xas_as_ai_agent.daily_limit', '30')
source = Source.create({'name': 'Cierre de caja prueba', 'xas_question': 'Cómo cerrar la caja',
    'xas_content': 'Abre el punto de venta y pulsa cerrar sesión.', 'xas_state': 'approved'})
assert source.xas_state == 'pending' and not source.xas_approved_by
source.action_approve()
assert source.xas_state == 'approved' and source.xas_approved_by == env.user and source.xas_approved_at
with patch.object(type(Agent), '_complete', side_effect=[json.dumps({'ids':[source.id]}),
        'En Odoo 19 cierra la sesión. https://www.odoo.com/documentation/test']):
    result = Agent._answer('test-db', 'review-test', 'Cómo cerrar caja', False)
    assert result['sources'] == [] and 'odoo' not in result['answer'].lower() and 'http' not in result['answer']
source.write({'xas_content': 'Contenido modificado.'})
assert source.xas_state == 'pending' and not source.xas_approved_by and not source.xas_approved_at
source.action_reject()
assert source.xas_state == 'rejected'
with patch.object(type(Agent), '_complete', return_value=json.dumps({'ids':[]})) as provider:
    for _ in range(2):
        result = Agent._answer('test-db', 'review-test', 'Pregunta singular prueba investigación', False)
        assert result['sources'] == [] and 'revisada' in result['answer']
        for call in provider.call_args_list:
            assert str(source.id) not in call.args[1] or 'Contenido modificado.' not in call.args[1]
proposals = Source.search([('xas_question','=','Pregunta singular prueba investigación')])
assert len(proposals) == 1 and proposals.xas_state == 'pending' and proposals.xas_research_state == 'queued'
try:
    with env.cr.savepoint():
        proposals.action_approve()
        raise AssertionError('Se aprobó investigación vacía')
except UserError:
    pass
# La investigación conserva las fuentes originales y no aprueba automáticamente.
params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
Source.search([('xas_research_state','=','queued'),('id','!=',proposals.id)]).write({'xas_research_state':'failed'})
with patch.object(type(Agent), '_research', return_value=('Solución propuesta TU ERP.', 'https://www.odoo.com/documentation/19.0/')), patch.object(type(Agent), '_suggest_keywords', return_value='solucion, consulta'):
    Source._cron_research()
assert proposals.xas_research_state == 'done' and proposals.xas_state == 'pending'
assert 'odoo.com' in proposals.xas_sources
proposals.action_approve()
assert proposals.xas_approved_by == env.user
# La acción RPC de aprobación no permite eludir los permisos de revisión.
user = env['res.users'].create({'name':'Revisor sin permiso', 'login':'review-no-permission',
    'group_ids':[(6,0,[env.ref('base.group_user').id])]})
try:
    with env.cr.savepoint():
        proposals.with_user(user).action_approve()
        raise AssertionError('Usuario sin permiso aprobó')
except AccessError:
    pass
assert 'odoo' not in _customer_brand('[Manual](https://www.odoo.com/help) Odoo 19').lower()
env.cr.rollback()
print('KNOWLEDGE_REVIEW_FLOW_OK')
