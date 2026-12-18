"""Clon aislado: controles cerrados y fallos persistentes sin espera obsoleta."""
import json
from unittest.mock import patch
from datetime import timedelta
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.addons.xas_as_ai_agent.models.guided_tour import KnowledgeTour
assert env.cr.dbname.startswith('xas_knowledge_test_')
env['ir.config_parameter'].sudo().set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
source = env['xas.ai.source'].create({'name': 'Preparar una venta', 'xas_content': 'Revisar los campos de la cotización.', 'xas_research_state': 'done'})
agent = env['xas.ai.agent']
try:
    with patch.object(type(agent), '_complete_json', return_value={'title': 'Preparar una cotización', 'steps': [
        {'control_id': 'field:sale.order:partner_id', 'content': 'Selecciona el cliente', 'tooltip_position': 'bottom',
         'trigger': 'button[name="action_confirm"]', 'run': 'click', 'xas_target_model': 'otro.modelo'}]}) as complete:
        title, steps = source._generate_tour_proposal(agent)
        assert steps[0]['trigger'] == '.o_form_view .o_field_widget[name="partner_id"]'
        assert steps[0]['xas_target_model'] == 'sale.order'
        assert steps[0]['run'] == 'edit'
        data = json.loads(complete.call_args.args[1])
        assert 'new' in data['ui_catalogue']['allowed_controls']
        assert 'action_confirm' not in json.dumps(data['ui_catalogue'])
    for step in ({'control_id': 'action_confirm', 'content': 'Confirmar'},
                 {'trigger': 'button[name="action_confirm"]', 'content': 'Confirmar', 'run': 'click', 'tooltip_position': 'bottom'}):
        with patch.object(type(agent), '_complete_json', return_value={'title': 'Preparar una venta', 'steps': [step]}):
            try:
                source._generate_tour_proposal(agent)
                raise AssertionError('Control fuera del catálogo aceptado')
            except ValidationError:
                pass
    with patch.object(type(agent), '_complete_json', return_value={'title': 'Preparar una cotización', 'steps': [
        {'control_id': 'field:sale.order:partner_id', 'content': 'Selecciona cliente'}]}) as complete:
        source._generate_tour_proposal(agent, correction=json.dumps({'browser_validation': {
            'visible_field_controls': [{'owner_model': 'sale.order', 'name': 'partner_id'}]}}))
        data = json.loads(complete.call_args.args[1])['ui_catalogue']
        assert 'field:sale.order:partner_id' in data['allowed_controls']
        assert 'field:sale.order:fiscal_position_id' not in data['allowed_controls']
        assert len(data['navigation_paths']) > 0
    source._browser_write({'xas_tour_generation': 'waiting'})
    super(KnowledgeTour, source).write({'xas_tour_retry_at': fields.Datetime.now() - timedelta(seconds=1),
        'xas_tour_wait_message': 'Espera antigua'})
    with patch.object(type(source), '_generate_tour_proposal', side_effect=ValidationError('Control no permitido: action_confirm')) as generate:
        result = source.action_generate_tour()
        assert generate.call_count == 2 and generate.call_args.kwargs['correction']['error']
    assert result['tag'] == 'display_notification'
    assert source.xas_tour_generation == 'failed' and not source.xas_tour_retry_at
    assert 'action_confirm' in source.xas_tour_wait_message and 'Espera antigua' not in source.xas_tour_wait_message
    assert not source.xas_tour_id and source.xas_tour_state == 'pending'
    supplier = env['xas.ai.source'].create({'name': 'Registrar un proveedor', 'xas_content': 'Indica su RFC.', 'xas_research_state': 'done'})
    with patch.object(type(agent), '_complete_json', return_value={'title': 'Preparar proveedor', 'steps': [
        {'control_id': 'field:res.partner:company_registry', 'content': 'Ingresa el RFC del proveedor'}]}):
        _, fixed_steps = supplier._generate_tour_proposal(agent)
        assert fixed_steps[0]['trigger'] == '.o_form_view .o_field_widget[name="vat"]'
        assert fixed_steps[0]['xas_target_model'] == 'res.partner'
        assert supplier.xas_tour_proposal_step_ids[0].xas_trigger == fixed_steps[0]['trigger']
    assert 'RFC' in supplier._tour_ui_catalogue()['field_definitions']['res.partner']['vat']['semantic_hint']
    print('TOUR_CLOSED_CONTROL_CATALOGUE_CONCRETE_FAILURE_AND_STALE_WAIT_CLEAR_OK')
finally:
    env.cr.rollback()
