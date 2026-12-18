"""Sólo clon aislado: borrado completo sin alterar pregunta ni solución."""
from odoo.exceptions import AccessError, UserError
assert env.cr.dbname.startswith('xas_knowledge_test_')
source = env['xas.ai.source'].create({'name': 'Proveedor de prueba', 'xas_question': 'Pregunta intacta',
    'xas_content': 'Solución intacta', 'xas_research_state': 'done'})
try:
    source._review_sync_proposal('Proveedor', [{'trigger': '.o_form_view .o_field_widget[name="vat"]',
        'content': 'Revisa RFC', 'run': 'edit', 'tooltip_position': 'bottom', 'xas_target_model': 'res.partner'}])
    before = (source.name, source.xas_question, source.xas_content, source.xas_state)
    recording = source._recording_snapshot()
    source._browser_write({'xas_tour_browser_state': 'running', 'xas_tour_browser_report': '{"test":true}',
        'xas_tour_browser_payload': '{}'})
    source.action_delete_tour()
    assert before == (source.name, source.xas_question, source.xas_content, source.xas_state)
    assert not source.xas_tour_proposal_step_ids and not source.xas_tour_id
    assert not source.xas_tour_browser_report and not source.xas_tour_browser_payload
    assert not source.xas_tour_browser_state and not source.xas_tour_generation
    assert not source.xas_tour_resume and not source.xas_tour_retry_at
    assert not source.xas_tour_approved_by and not source.xas_tour_tested
    assert source._recording_snapshot() != recording
    assert source._browser_finish({'ok': True}) is False
    try:
        source.write({'xas_tour_reset_revision': 0})
        raise AssertionError('Revisión falsificable')
    except AccessError:
        pass
    tour = env['web_tour.tour'].create({'name': 'xas_guided_draft_delete_test', 'url': '/tu_erp',
        'custom': True})
    source.write({'xas_tour_id': tour.id})
    source.action_delete_tour()
    assert not tour.exists()
    print('TOUR_DELETE_PRESERVES_SOLUTION_CLEARS_EVIDENCE_CANCELS_JOB_AND_INVALIDATES_RECORDING_OK')
finally:
    env.cr.rollback()
