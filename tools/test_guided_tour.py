# Coder: Giovany Villarreal (giv@analytica.space)
"""Ejecutar únicamente en una copia aislada mediante odoo-bin shell."""
from unittest.mock import patch
import json
import os
from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.xas_as_ai_agent.models.ai_responses import ProviderError
from odoo.addons.xas_as_ai_agent.models.guided_tour import KnowledgeTour

assert env.cr.dbname.startswith('xas_knowledge_test_'), 'Sólo bases de prueba'
params = env['ir.config_parameter'].sudo()
sandbox_database = os.environ.get('XAS_TOUR_TEST_SANDBOX', 'xas-tour-preview')
params.set_param('xas_as_ai_agent.tour_preview_database', sandbox_database)
params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
params.set_param('xas_as_ai_agent.tour_preview_url', 'https://%s.analyticaspace.online' % sandbox_database)
catalogue_source = env['xas.ai.source'].create({'name': 'Configurar métodos de pago POS',
    'xas_question': 'Cómo configurar un método de pago POS', 'xas_content': 'Propuesta de prueba.'})
catalogue = catalogue_source._tour_ui_catalogue()
payment_path = next(path for path in catalogue['navigation_paths']
    if path['destination'] == 'point_of_sale.menu_pos_payment_method')
assert [item['trigger'] for item in payment_path['steps']] == [
    '.modern_sidebar_item[data-menu="point_of_sale.menu_point_root"]',
    '[data-menu-xmlid="point_of_sale.menu_point_config_product"]',
    '[data-menu-xmlid="point_of_sale.menu_pos_payment_method"]']
definitions = catalogue['field_definitions']['pos.payment.method']
assert definitions['journal_id']['relation'] == 'account.journal'
assert 'choices' in definitions['payment_method_type']
source = env['xas.ai.source'].create({'name': 'Consultar los productos de TU ERP',
    'xas_question': 'Cómo consultar los productos', 'xas_content': 'Abre Inventario y consulta Productos.',
    'xas_research_state': 'done', 'xas_documentation_version': '19.0'})
native = env['web_tour.tour']
steps = [{'trigger': '.modern_sidebar_item[data-menu="stock.menu_stock_root"]',
    'content': 'Abre Inventario para consultar tus productos.', 'run': 'click', 'tooltip_position': 'bottom'}]
for unsafe in ['click .otro', 'javascript:alert(1)', 'text datos', 'click && click']:
    try:
        native._validate_help_steps([dict(steps[0], run=unsafe)])
        raise AssertionError('Interacción insegura aceptada')
    except ValidationError:
        pass
title = 'Consultar productos en TU ERP'
for provider_results in ([ProviderError('quota', 'Cuota agotada.')],
        [json.dumps({'title': title, 'steps': [dict(steps[0], trigger='.inventado')]}),
         ProviderError('quota', 'Cuota agotada.')]):
    with patch.object(type(env['xas.ai.agent']), '_complete', side_effect=provider_results):
        from odoo import fields
        result = source.action_generate_tour()
        assert result['tag'] == 'display_notification'
        assert source.xas_tour_generation == 'waiting' and source.xas_tour_retry_at
        assert 'CDMX' in source.xas_tour_wait_message
        assert source.xas_tour_resume.get('digest')
        # No gastar llamadas antes de vencer la espera.
        with patch.object(type(env['xas.ai.agent']), '_complete', side_effect=AssertionError('Llamada anticipada')):
            source.action_generate_tour()
        super(KnowledgeTour, source).write({'xas_tour_retry_at': fields.Datetime.now()})
    assert not source.xas_tour_id and not source.xas_tour_browser_state
with patch.object(type(env['xas.ai.agent']), '_complete', return_value=json.dumps({'title': title, 'steps': steps})):
    source.action_generate_tour()
assert source.xas_tour_browser_state == 'queued' and not source.xas_tour_id
# Prueba unitaria del consumo privado de resultados; NO es evidencia de un navegador real.
source._browser_write({'xas_tour_browser_state': 'running'})
assert source._browser_finish({'ok': True, 'evidence': [{'visible': True}]})
assert source.xas_tour_id.custom
assert source.xas_tour_id.xas_help_title == title
assert source.xas_tour_id.display_name == title
assert source.xas_tour_id.name == 'xas_guided_draft_%s' % source.id
assert source.xas_tour_id.xas_is_help_tour
assert source.xas_tour_id.name in source.xas_tour_id.sharing_url
assert native.name_search(title)[0][0] == source.xas_tour_id.id
native_plain = native.create({'name': 'untouched_native_test_tour'})
assert native_plain.display_name == native_plain.name and not native_plain.xas_is_help_tour
assert source.xas_tour_state == 'pending' and not source._published_tour()
# La inspección se hace contra el modelo/vista real del sandbox, sin guardar operaciones.
step = source.xas_tour_id.step_ids[0]
original = step.trigger
step.write({'trigger': '.o_field_widget[name="type"]', 'xas_target_model': 'pos.payment.method'})
from odoo.modules.registry import Registry
from odoo import api, SUPERUSER_ID
with Registry(sandbox_database).cursor() as cursor:
    sandbox = api.Environment(cursor, SUPERUSER_ID, {})
    try:
        source.xas_tour_id._check_sandbox_controls(sandbox)
        raise AssertionError('Campo oculto aceptado')
    except UserError as error:
        assert 'no es visible' in str(error)
    step.write({'trigger': '.o_field_widget[name="name"]'})
    source.xas_tour_id._check_sandbox_controls(sandbox)
    step.write({'trigger': '.o_menu_item[data-menu="pos_config"]'})
    try:
        source.xas_tour_id._check_sandbox_controls(sandbox)
        raise AssertionError('Menú inventado aceptado')
    except UserError as error:
        assert 'inexistente' in str(error) or 'lateral' in str(error)
    step.write({'trigger': '[data-menu-xmlid="point_of_sale.menu_pos_payment_method"]'})
    try:
        source.xas_tour_id._check_sandbox_controls(sandbox)
        raise AssertionError('Se aceptó un menú interno sin abrir la aplicación')
    except UserError as error:
        assert 'Antes de' in str(error)
step.write({'trigger': original, 'xas_target_model': False})
old_tour = source.xas_tour_id
old_steps = [(s.trigger, s.content) for s in old_tour.step_ids]
for bad_step in [dict(steps[0], trigger='.inventado_por_ia'),
        dict(steps[0], trigger='[data-menu-xmlid="point_of_sale.menu_pos_payment_method"]'),
        dict(steps[0], trigger='.o_form_view .o_field_widget[name="name"]',
             xas_target_model='pos.payment.method', run='edit')]:
    with patch.object(type(env['xas.ai.agent']), '_complete', return_value=json.dumps({'title': title, 'steps': [bad_step]})):
        result = source.action_generate_tour()
        assert result['tag'] == 'display_notification'
        assert source.xas_tour_generation == 'failed' and not source.xas_tour_retry_at
        assert 'No se pudo validar' in source.xas_tour_wait_message
    assert source.xas_tour_id == old_tour
    assert [(s.trigger, s.content) for s in old_tour.step_ids] == old_steps
valid_payment = [dict(item, run='click', tooltip_position='bottom') for item in payment_path['steps']]
valid_payment += [{'trigger': '.o_list_button_add', 'content': 'Abre Nuevo', 'run': 'click'},
    {'trigger': '.o_form_view .o_field_widget[name="name"]', 'content': 'Revisa el nombre',
     'run': 'edit', 'xas_target_model': 'pos.payment.method'}]
tour_count = native.search_count([])
catalogue_source._validate_tour_candidate(valid_payment)
assert native.search_count([]) == tour_count, 'Validar no debe guardar un recorrido temporal'
hidden_payment = [dict(item) for item in valid_payment]
hidden_payment[-1]['trigger'] = '.o_form_view .o_field_widget[name="type"]'
try:
    catalogue_source._validate_tour_candidate(hidden_payment)
    raise AssertionError('Se aceptó un campo oculto en la propuesta')
except UserError as error:
    assert 'No se modificó' in str(error)
for invalid in ['{"steps": [', json.dumps({'steps': [json.dumps(steps[0])]}),
                json.dumps({'steps': [dict(steps[0], run='click && click')]}),
                json.dumps({'steps': []}), json.dumps({'title': None, 'steps': steps}),
                json.dumps({'title': ' ', 'steps': steps}),
                json.dumps({'title': 'x' * 121, 'steps': steps})]:
    with patch.object(type(env['xas.ai.agent']), '_complete', return_value=invalid):
        result = source.action_generate_tour()
        assert result['tag'] == 'display_notification'
        assert result['params']['type'] == 'warning'
        assert source.xas_tour_generation == 'failed' and not source.xas_tour_retry_at
    assert source.xas_tour_id == old_tour
    assert source.xas_tour_id.xas_help_title == title
    assert [(s.trigger, s.content) for s in old_tour.step_ids] == old_steps
try:
    source.write({'xas_tour_state': 'approved'})
    raise AssertionError('Aprobación directa aceptada')
except AccessError:
    pass
try:
    source.action_approve_tour()
    raise AssertionError('Publicación sin comprobar pasos aceptada')
except UserError:
    pass
source._review('approved')
source.action_validate_tour_browser()
source._browser_write({'xas_tour_browser_state': 'running'})
assert source._browser_finish({'ok': True, 'evidence': [{'visible': True}]})
source.xas_tour_proposal_step_ids.write({'xas_human_validated': True})
source.xas_tour_tested = True
source.action_approve_tour()
published = source._published_tour()
assert published and published['name'].startswith('xas_help_')
assert published['label'] == title
agent = env['xas.ai.agent']
payload = agent._dispatch('don-gio', 'test-guidance', 'Cliente de prueba', 'tour',
    {'tour_name': published['name']})
assert payload['steps'][0]['run'] == 'click' and payload['custom']
assert payload['url'] == '/tu_erp' and payload['name'] == published['name']
try:
    agent._dispatch('don-gio', 'test-guidance', 'Cliente de prueba', 'tour',
        {'tour_name': published['name'][:-1] + ('a' if published['name'][-1] != 'a' else 'b')})
    raise AssertionError('Versión incorrecta del recorrido aceptada')
except UserError:
    pass
source.xas_tour_id.step_ids.write({'content': 'Instrucción corregida.'})
assert source.xas_tour_state == 'pending' and not source.xas_tour_tested
assert not source._published_tour()
try:
    agent._dispatch('don-gio', 'test-guidance', 'Cliente de prueba', 'tour',
        {'tour_name': published['name']})
    raise AssertionError('Recorrido retirado todavía accesible')
except UserError:
    pass
source.action_validate_tour_browser()
source._browser_write({'xas_tour_browser_state': 'running'})
assert source._browser_finish({'ok': True, 'evidence': [{'visible': True}]})
source.xas_tour_proposal_step_ids.write({'xas_human_validated': True})
source.xas_tour_tested = True
source.action_approve_tour()
source.write({'xas_content': 'Nueva solución.'})
assert source.xas_tour_state == 'pending' and not source._published_tour()
source._review('approved')
source.action_validate_tour_browser()
source._browser_write({'xas_tour_browser_state': 'running'})
assert source._browser_finish({'ok': True, 'evidence': [{'visible': True}]})
source.xas_tour_proposal_step_ids.write({'xas_human_validated': True})
source.xas_tour_tested = True
source.action_approve_tour()
technical_name = source.xas_tour_id.name
source.xas_tour_id.xas_help_title = 'Revisar productos en TU ERP'
assert source.xas_tour_state == 'pending' and not source.xas_tour_tested
assert not source._published_tour()
assert source.xas_tour_id.name == technical_name
source.action_validate_tour_browser()
source._browser_write({'xas_tour_browser_state': 'running'})
assert source._browser_finish({'ok': True, 'evidence': [{'visible': True}]})
source.xas_tour_proposal_step_ids.write({'xas_human_validated': True})
source.xas_tour_tested = True
source.action_approve_tour()
source.xas_tour_id.step_ids.unlink()
assert not source._published_tour()
env.cr.rollback()
print('GUIDED_TOUR_GENERATION_SEPARATE_REVIEW_INVALIDATION_AND_SAFE_STEPS_OK')
