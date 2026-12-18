# Coder: Giovany Villarreal (giv@analytica.space)
"""Sólo copias desechables; los cambios del sandbox se revierten explícitamente."""
import json
import os
from types import SimpleNamespace
from unittest.mock import patch
from datetime import timedelta
from odoo import api, fields, SUPERUSER_ID
from odoo.exceptions import UserError, AccessError
from odoo.modules.registry import Registry
from odoo.addons.xas_as_ai_agent.models import visual_tour

assert env.cr.dbname.startswith('xas_knowledge_test_')
database=os.environ['XAS_TOUR_TEST_SANDBOX']
assert database.startswith('xas-tour-preview-visual-test-')
params=env['ir.config_parameter'].sudo()
params.set_param('xas_as_ai_agent.tour_preview_database', database)
params.set_param('xas_as_ai_agent.admin_db', env.cr.dbname)
params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
params.set_param('xas_as_ai_agent.tour_preview_url', 'https://%s.analyticaspace.online' % database)
source=env['xas.ai.source'].create({'name':'Cómo registrar un producto', 'xas_question':'Cómo registrar un producto',
    'xas_content':'Abre Inventario y revisa Productos.', 'xas_research_state':'done'})
step={'trigger':'.modern_sidebar_item[data-menu="stock.menu_stock_root"]',
    'content':'Abre Inventario.', 'run':'click', 'tooltip_position':'bottom'}
agent=env['xas.ai.agent']
bad=dict(step,trigger='.o_form_view .o_form_button_save')
with patch.object(type(agent),'_complete',side_effect=[
        json.dumps({'title':'Consultar productos','steps':[bad]}),
        json.dumps({'title':'Consultar productos','steps':[step]})]) as provider:
    source.action_generate_tour()
    assert provider.call_count==2
assert source.xas_tour_browser_state=='queued' and not source.xas_tour_id
source._browser_write({'xas_tour_browser_state':'running'})
assert source._browser_finish({'ok':True,'evidence':[{'visible':True}]})
assert source.xas_tour_id.step_ids.trigger==step['trigger']
previous=source.xas_tour_id
old_signature=source._tour_digest()
with patch.object(type(agent),'_complete',return_value=json.dumps({'title':'Consultar productos','steps':[bad]})) as provider:
    try:
        source.action_generate_tour()
        raise AssertionError('Se aceptó un paso Guardar')
    except UserError:
        pass
    assert provider.call_count==2
assert source.xas_tour_id==previous and source._tour_digest()==old_signature
action=source.action_record_tour()
assert action['type']=='ir.actions.act_url' and database+'.analyticaspace.online/xas/access?' in action['url']
assert source.xas_tour_id==previous and source._tour_digest()==old_signature
with Registry(database).cursor() as cursor:
    sandbox=api.Environment(cursor,SUPERUSER_ID,{})
    reviewer=sandbox['res.users'].search([('login','=','xas-tour-reviewer')],limit=1)
    assert reviewer and reviewer.has_group('base.group_system')
    recording=sandbox['web_tour.tour'].search([('name','=',source._recording_name())])
    assert recording.xas_recording_mode and not recording.step_ids
    recording=recording.with_user(reviewer)
    fake=SimpleNamespace(session={'xas_help_preview':recording.name,
        'xas_support_expires_at':fields.Datetime.to_string(fields.Datetime.now()+timedelta(minutes=15))})
    with patch.object(visual_tour,'request',fake):
        assert recording.action_save_visual_recording('Consultar Inventario',[step],recording.xas_recording_nonce)
        for invalid in ([bad],[dict(step,run='edit secreto')],[dict(step,value='secreto')]):
            try:
                recording.action_save_visual_recording('No válido',invalid,recording.xas_recording_nonce)
                raise AssertionError('Se aceptó un control o dato no admitido')
            except UserError:
                pass
        fake.session['xas_support_expires_at']='2000-01-01 00:00:00'
        try:
            recording.action_save_visual_recording('No válido',[step],recording.xas_recording_nonce)
            raise AssertionError('Sesión vencida aceptada')
        except AccessError:
            pass
    cursor.commit()
source.action_import_recorded_tour()
assert source.xas_tour_id==previous and source.xas_tour_id.xas_help_title=='Consultar Inventario'
assert source.xas_tour_state=='pending' and not source.xas_tour_tested and not source._published_tour()
# La grabación no puede sobrescribir un recorrido modificado después de abrirla.
try:
    source.action_import_recorded_tour()
    raise AssertionError('Grabación obsoleta aceptada')
except UserError:
    pass
# Nuevo funciona tanto si el menú abre lista como si abre tarjetas.
catalogue=source._tour_ui_catalogue()
path=next(path for path in catalogue['navigation_paths']
          if 'stock.menu_stock_root' in path['steps'][0]['trigger'])
recorded_steps=[dict(item, run='click', tooltip_position='bottom') for item in path['steps']]
recorded_steps.extend([
    {'trigger':'.o_list_button_add, .o-kanban-button-new', 'content':'Pulsa Nuevo.',
     'run':'click', 'tooltip_position':'bottom'},
    {'trigger':'.o_form_view .o_field_widget[name="name"]', 'content':'Indica el nombre.',
     'run':'edit', 'tooltip_position':'bottom', 'xas_target_model':'product.template'}])
source._validate_tour_candidate(recorded_steps)
env.cr.rollback()
print('VISUAL_RECORDING_IMPORT_AI_REPAIR_REVIEW_AND_EXPIRY_OK')
