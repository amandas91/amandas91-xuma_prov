"""Sólo clon: importar conserva pasos seguros sin acreditar validez funcional."""
from unittest.mock import patch
from odoo.exceptions import UserError
assert env.cr.dbname.startswith('xas_knowledge_test_')
try:
    source = env['xas.ai.source'].create({'name': 'Grabación arbitraria', 'xas_content': 'Solución intacta'})
    steps = [dict(trigger='.o_form_view .o_field_widget[name="%s"]' % field,
        content='Revisa %s' % field, run='edit', tooltip_position='bottom',
        xas_target_model='res.partner') for field in ('name', 'email', 'phone', 'vat')]
    def validate(record, candidate):
        if len(candidate) >= 2:
            raise UserError('Campo incompatible de prueba')
    with patch.object(type(source), '_validate_tour_candidate', validate):
        result = source._import_recorded_proposal('Revisar contactos', steps)
    rows = source.xas_tour_proposal_step_ids
    assert len(rows) == 4 and [row._payload() for row in rows] == steps
    assert rows.mapped('xas_auto_state') == ['pending', 'failed', 'pending', 'pending']
    assert not any(rows.mapped('xas_human_validated'))
    assert not source.xas_tour_id and source.xas_tour_state == 'pending'
    assert not source.xas_tour_tested and not source.xas_tour_browser_signature
    assert source.xas_content == 'Solución intacta'
    assert 'Se conservaron todos' in result['params']['message']
    before = rows.ids
    unsafe = [dict(steps[0], trigger='.o_form_view .o_form_button_save', run='click')]
    try:
        source._import_recorded_proposal('No permitido', unsafe)
        raise AssertionError('Se aceptó un control inseguro')
    except UserError:
        pass
    assert source.xas_tour_proposal_step_ids.ids == before
    with patch.object(type(source), '_validate_tour_candidate', return_value=None):
        source._import_recorded_proposal('Propuesta segura', steps)
    assert source.xas_tour_proposal_step_ids.mapped('xas_auto_state') == ['pending'] * 4
    assert not source.xas_tour_id and not source.xas_tour_tested
    print('RECORDED_PROPOSAL_IMPORT_PRESERVES_STEPS_WITHOUT_PUBLICATION_OK')
finally:
    env.cr.rollback()
