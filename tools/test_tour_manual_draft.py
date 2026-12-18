"""Sólo clon: una propuesta fallida puede abrirse sin publicar ni perder evidencia."""
from unittest.mock import patch
from odoo.exceptions import UserError
assert env.cr.dbname.startswith('xas_knowledge_test_')
source = env['xas.ai.source'].create({'name': 'Proveedor manual', 'xas_content': 'Solución intacta'})
step = {'trigger': '.o_form_view .o_field_widget[name="campo_inexistente"]', 'content': 'Revisa el campo',
    'run': 'edit', 'tooltip_position': 'bottom', 'xas_target_model': 'res.partner'}
try:
    source._review_sync_proposal('Revisar proveedor', [step])
    source._review_browser_result({'failed_step': 1, 'error': 'No visible'})
    before = (source.xas_tour_id, source.xas_tour_state, source.xas_tour_proposal_step_ids.xas_auto_state,
        source.xas_tour_proposal_step_ids.xas_human_validated, source.xas_content)
    def open_copy(draft, recording=False, review_draft=False):
        assert review_draft and not recording
        assert draft.name.startswith('xas_guided_draft_review_')
        assert draft.step_ids.trigger == step['trigger']
        assert draft.step_ids.xas_target_model == 'res.partner'
        return {'type': 'ir.actions.act_url', 'url': 'https://example.invalid/test', 'target': 'new'}
    with patch.object(type(env['web_tour.tour']), '_open_help_sandbox', open_copy), patch.object(
            type(source), '_validate_tour_candidate', side_effect=AssertionError('No exigir validez funcional')):
        assert source.action_preview_proposed_steps()['target'] == 'new'
    assert before == (source.xas_tour_id, source.xas_tour_state, source.xas_tour_proposal_step_ids.xas_auto_state,
        source.xas_tour_proposal_step_ids.xas_human_validated, source.xas_content)
    source.xas_tour_proposal_step_ids.write({'xas_run': 'click', 'xas_trigger': '.o_form_view .o_form_button_save'})
    try:
        source.action_preview_proposed_steps()
        raise AssertionError('Guardar inseguro aceptado')
    except UserError:
        pass
    print('MANUAL_FAILED_DRAFT_PREVIEW_PRESERVES_EVIDENCE_AND_REJECTS_UNSAFE_STEPS_OK')
finally:
    env.cr.rollback()
