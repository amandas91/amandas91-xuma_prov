"""Sólo clon: importar una captura reemplaza una fila, no el recorrido completo."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch
from odoo import Command
from odoo.exceptions import UserError
from odoo.addons.xas_as_ai_agent.models import tour_step_review
assert env.cr.dbname.startswith('xas_knowledge_test_')
try:
    params = env['ir.config_parameter'].sudo()
    params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
    params.set_param('xas_as_ai_agent.tour_preview_database', 'xas-tour-preview-step-test')
    params.set_param('xas_as_ai_agent.is_tour_sandbox', 'True')
    source = env['xas.ai.source'].create({'name': 'Corregir proveedor', 'xas_content': 'Solución intacta'})
    base = {'trigger': '.o_list_button_add, .o-kanban-button-new', 'content': 'Nuevo anterior',
        'run': 'click', 'tooltip_position': 'bottom'}
    source._review_sync_proposal('Proveedor', [base, dict(base, content='Otro paso')])
    rows = source.xas_tour_proposal_step_ids
    rows.write({'xas_human_validated': True})
    name, signature = rows[0]._correction_identity()
    def opener(draft, recording=False, review_draft=False):
        assert recording and draft.xas_recording_single_step and draft.name == name
        assert not draft.step_ids
        return {'type': 'ir.actions.act_url', 'target': 'new'}
    with patch.object(type(env['web_tour.tour']), '_open_help_sandbox', opener):
        assert rows[0].action_record_correction()['target'] == 'new'
    env['web_tour.tour'].create({'name': name, 'url': '/tu_erp', 'custom': True,
        'xas_recording_mode': True, 'xas_recording_single_step': True, 'xas_recording_signature': signature,
        'step_ids': [Command.create(dict(base, trigger='.o_list_button_add', content='Pulsa el Nuevo correcto'))]})
    with patch.object(tour_step_review, 'Registry', return_value=SimpleNamespace(cursor=lambda: nullcontext(env.cr))):
        rows[0].action_apply_correction()
        assert rows[0].xas_trigger == '.o_list_button_add'
        assert rows[0].xas_content == 'Pulsa el Nuevo correcto'
        assert not rows[0].xas_human_validated and rows[0].xas_auto_state == 'pending'
        assert rows[1].xas_content == 'Otro paso' and rows[1].xas_human_validated
        assert len(source.xas_tour_proposal_step_ids) == 2 and source.xas_content == 'Solución intacta'
        try:
            rows[0].action_apply_correction()
            raise AssertionError('Se permitió reutilizar una captura obsoleta')
        except UserError:
            pass
    print('SINGLE_STEP_RECORDING_IMPORT_PRESERVES_OTHER_ROWS_AND_REJECTS_STALE_CAPTURE_OK')
finally:
    env.cr.rollback()
