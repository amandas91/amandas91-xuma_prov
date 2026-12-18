"""Sólo clon aislado: colores por evidencia y revisión humana independiente."""
from odoo import fields
from odoo.exceptions import AccessError, UserError
assert env.cr.dbname.startswith('xas_knowledge_test_')
source = env['xas.ai.source'].create({'name': 'Revisar proveedor', 'xas_content': 'Datos de prueba', 'xas_research_state': 'done'})
steps = [{'trigger': '.o_form_view .o_field_widget[name="%s"]' % name, 'content': 'Revisa %s' % name,
    'run': 'edit', 'tooltip_position': 'bottom', 'xas_target_model': 'res.partner'} for name in ('name', 'vat', 'email')]
try:
    source._review_sync_proposal('Revisar proveedor', steps)
    source._review_browser_result({'evidence': [{'step': 1, 'visible': True}], 'failed_step': 2, 'error': 'Control no visible'})
    rows = source.xas_tour_proposal_step_ids
    assert rows.mapped('xas_auto_state') == ['passed', 'failed', 'pending']
    assert not any(rows.mapped('xas_human_validated'))
    rows[0].write({'xas_human_validated': True})
    rows[1].write({'xas_human_validated': True})
    assert rows[0].xas_checked_by == env.user and rows[0].xas_checked_at
    source._review_sync_proposal('Revisar proveedor', steps)
    assert rows[0].xas_human_validated and rows[0].xas_auto_state == 'passed'
    rows[1].write({'xas_content': 'Corrige y revisa RFC'})
    assert not rows[1].xas_human_validated and not rows[1].xas_checked_by
    assert rows[1].xas_auto_state == 'pending' and rows[0].xas_human_validated
    try:
        rows[1].write({'xas_auto_state': 'passed'})
        raise AssertionError('Evidencia automática falsificable')
    except AccessError:
        pass
    try:
        source.action_approve_tour()
        raise AssertionError('Aprobación sin validar todos los pasos')
    except UserError as error:
        assert 'cada paso' in str(error)
    source.write({'xas_content': 'La solución cambió'})
    assert not any(rows.mapped('xas_human_validated'))
    assert len(source.xas_tour_proposal_step_ids) == 3
    print('TOUR_STEP_COLORS_EVIDENCE_HUMAN_STAMPS_EDIT_INVALIDATION_AND_APPROVAL_GATE_OK')
finally:
    env.cr.rollback()
