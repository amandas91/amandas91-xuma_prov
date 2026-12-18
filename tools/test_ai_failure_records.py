# Coder: Giovany Villarreal (giv@analytica.space)
from unittest.mock import patch
from odoo.addons.xas_as_ai_agent.models.ai_responses import ResponseFormatError, ProviderError

assert env.cr.dbname.startswith('xas_knowledge_test_')
params = env['ir.config_parameter'].sudo()
params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
Source = env['xas.ai.source']
# Aísla la cola sólo dentro de esta transacción de la copia.
Source.search([('xas_state', '=', 'pending'), ('xas_research_state', '=', 'queued')]).write({'active': False})
source = Source.create({'name': 'Prueba de motivo de fallo', 'xas_content': 'Pendiente de investigación.',
    'xas_question': 'Cómo crear una compra de pruebaregistro', 'xas_research_state': 'queued'})
agent = env['xas.ai.agent']
cases = [
    (ResponseFormatError('Formato inválido'), 'formato incompleto o inválido'),
    (ProviderError('quota', 'El proveedor alcanzó su límite de consultas o tokens.'), 'límite'),
    (ProviderError('credentials', 'El proveedor rechazó la clave o los permisos de IA.'), 'clave'),
    (ValueError('Sin evidencia recuperada'), 'documentación'),
]
for error, text in cases:
    source.write({'xas_research_state': 'queued', 'xas_research_error': False})
    with patch.object(type(agent), '_research', side_effect=error):
        Source._cron_research()
    assert source.xas_research_state == 'failed'
    assert text in source.xas_research_error
    assert source.xas_state == 'pending'
    assert source.xas_content == 'Pendiente de investigación.'
env.cr.rollback()
print('AI_FAILURE_CAUSES_STORED_WITHOUT_PUBLISHING_OK')
