"""Sólo clon aislado. Sin llamadas HTTP ni publicaciones de recorridos."""
from datetime import timedelta
from unittest.mock import patch
from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.addons.xas_as_ai_agent.models.ai_responses import ProviderError
from odoo.addons.xas_as_ai_agent.models.guided_tour import KnowledgeTour

assert env.cr.dbname.startswith('xas_knowledge_test_')
params = env['ir.config_parameter'].sudo()
params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
sources = env['xas.ai.source']
sources.search([('xas_tour_generation', 'in', ['queued', 'waiting'])])._browser_write({'xas_tour_generation': 'failed'})
source = sources.create({'name': 'Prueba de reanudación', 'xas_question': 'Consultar productos',
    'xas_content': 'Solución de prueba', 'xas_research_state': 'done'})
title, steps = 'Consultar productos', [{'trigger': '.o_list_button_add', 'content': 'Prueba', 'run': 'click'}]
future = fields.Datetime.now() + timedelta(minutes=2)
cls = type(source)
try:
    with patch.object(cls, '_generate_tour_proposal', side_effect=[(title, steps), ProviderError('quota', 'Espera', retry_at=future)]) as generate, \
            patch.object(cls, '_validate_tour_candidate', side_effect=UserError('Corregir navegación')):
        source.action_generate_tour()
        assert generate.call_count == 2
    assert source.xas_tour_generation == 'waiting'
    assert source.xas_tour_resume['steps'] == steps
    assert source.xas_tour_retry_at == future and 'CDMX' in source.xas_tour_wait_message
    with patch.object(cls, '_generate_tour_proposal', side_effect=AssertionError('Antes de la espera')):
        source.action_generate_tour()
        sources._cron_generate_tour()
    super(KnowledgeTour, source).write({'xas_tour_retry_at': fields.Datetime.now() - timedelta(seconds=1)})
    # Al retomar conserva la propuesta: sólo pide la corrección, no vuelve a generar la primera.
    with patch.object(cls, '_generate_tour_proposal', return_value=(title, steps)) as generate, \
            patch.object(cls, '_validate_tour_candidate', side_effect=[UserError('Corregir navegación'), None]), \
            patch.object(cls, '_queue_tour_browser', return_value={'tag': 'browser-check'}) as browser:
        sources._cron_generate_tour()
        assert generate.call_count == 1 and generate.call_args.kwargs['correction']
        assert browser.call_count == 1
    assert not source.xas_tour_resume and not source.xas_tour_retry_at
    assert not source.xas_tour_id and source.xas_tour_state == 'pending'
    # Firma de entrada: no reusar pasos si cambia la solución durante la espera.
    source._wait_for_tour_quota(ProviderError('quota', 'Espera'), {'title': title, 'steps': steps})
    source.write({'xas_content': 'Solución modificada'})
    super(KnowledgeTour, source).write({'xas_tour_retry_at': fields.Datetime.now()})
    with patch.object(cls, '_generate_tour_proposal', return_value=(title, steps)) as generate, \
            patch.object(cls, '_validate_tour_candidate'), patch.object(cls, '_queue_tour_browser', return_value={}):
        source.action_generate_tour()
        assert generate.call_count == 1 and generate.call_args.kwargs.get('correction') is None
    for count in range(6):
        source._wait_for_tour_quota(ProviderError('quota', 'Espera'), {})
    assert source.xas_tour_generation == 'failed' and not source.xas_tour_retry_at
    try:
        source.write({'xas_tour_resume': {'steps': steps}})
        raise AssertionError('Checkpoint modificable por RPC')
    except AccessError:
        pass
    print('TOUR_QUOTA_DUE_RESUME_PRESERVATION_INPUT_SIGNATURE_AND_RETRY_CAP_OK')
finally:
    env.cr.rollback()
