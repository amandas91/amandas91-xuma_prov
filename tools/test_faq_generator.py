# Coder: Giovany Villarreal (giv@analytica.space)
# Ejecutar únicamente con odoo-bin shell en una copia de prueba.
import json
from datetime import timedelta
from unittest.mock import patch
from odoo import fields
from odoo.exceptions import ValidationError

assert env.cr.dbname.startswith('xas_knowledge_test_')
params = env['ir.config_parameter'].sudo()
params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
Source = env['xas.ai.source']
agent = env['xas.ai.agent']
params.set_param('xas_as_ai_agent.faq_enabled', 'False')
with patch.object(type(agent), '_complete', side_effect=AssertionError('Desactivado no debe consumir IA')) as provider:
    Source._cron_generate_faq()
    provider.assert_not_called()
params.set_param('xas_as_ai_agent.faq_enabled', 'True')
params.set_param('xas_as_ai_agent.faq_batch', '3')
Source.create({'name': 'Crear compras', 'xas_content': 'Contenido manual pendiente.'})
questions = ['¿Cómo hago una operación faqpruebacreacion?',
             '¿Qué datos necesito para crear una operación faqpruebacreacion?',
             '¿Qué pasos sigo para registrar un pedido de compra y verificar su estado?',
             '¿Cómo consultar un procedimiento faqpruebaconsulta?']
with patch.object(type(agent), '_complete', return_value=json.dumps({'questions': questions})):
    Source._cron_generate_faq()
    records = Source.search([('xas_origin', '=', 'faq_agent'), ('xas_question', 'ilike', 'faqprueba')])
    assert len(records) == 2
    assert not Source.search_count([('xas_origin', '=', 'faq_agent'),
        ('xas_question', '=', questions[2]), ('create_date', '>=', records[0].create_date)])
    assert all(s.xas_state == 'pending' and s.xas_research_state == 'queued' and s.xas_faq_generated_at for s in records)
    Source._cron_generate_faq()
    assert Source.search_count([('xas_origin', '=', 'faq_agent'), ('xas_question', 'ilike', 'faqprueba')]) == 2
with patch.object(type(agent), '_complete', return_value='invalid JSON'):
    Source._cron_generate_faq()
assert 'No se pudieron' in params.get_param('xas_as_ai_agent.faq_last_result')
# Los ajustes controlan la tarea nativa y el próximo intervalo.
settings = env['res.config.settings'].create({'xas_ai_key': 'test-key',
    'xas_faq_enabled': True, 'xas_faq_interval': 10, 'xas_faq_interval_type': 'minutes', 'xas_faq_batch': 2})
settings.set_values()
cron = env.ref('xas_as_ai_agent.cron_faq_generator')
assert cron.active and cron.interval_number == 10 and cron.interval_type == 'minutes'
settings.xas_faq_enabled = False
settings.set_values()
assert not cron.active
# La ejecución manual funciona sin activar la programación y mueve el próximo intervalo.
before = fields.Datetime.now()
with patch.object(type(agent), '_complete', return_value=json.dumps({'questions': questions})) as provider:
    action = settings.action_execute_faq_now()
    assert provider.called
assert action['tag'] == 'display_notification'
assert not cron.active
assert before + timedelta(minutes=10) <= cron.nextcall <= fields.Datetime.now() + timedelta(minutes=10)
settings.xas_faq_enabled = True
with patch.object(type(agent), '_complete', return_value=json.dumps({'questions': questions})):
    settings.action_execute_faq_now()
assert cron.active
params.set_param('xas_tu_erp_base.admin_db', 'other-admin')
params.set_param('xas_as_ai_agent.faq_enabled', 'True')
with patch.object(type(agent), '_complete', side_effect=AssertionError('Una base cliente no debe generar preguntas')) as provider:
    Source._cron_generate_faq()
    provider.assert_not_called()
env.cr.rollback()
print('FAQ_GENERATOR_ORIGIN_DEDUP_SCHEDULE_AND_DISABLE_OK')
