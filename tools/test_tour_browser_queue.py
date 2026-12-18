"""Pruebas de cola/seguridad en copia desechable, sin simular evidencia productiva."""
import json
from odoo.exceptions import AccessError, UserError

assert env.cr.dbname.startswith('xas_knowledge_test_')
source = env['xas.ai.source'].create({'name': 'Prueba aislada de navegador',
    'xas_content': 'Abre Inventario.', 'xas_research_state': 'done'})
steps = [{'trigger': '.modern_sidebar_item[data-menu="stock.menu_stock_root"]',
    'content': 'Abre Inventario.', 'run': 'click', 'tooltip_position': 'bottom'}]
params = env['ir.config_parameter'].sudo()
params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
params.set_param('xas_as_ai_agent.tour_preview_database', 'xas-tour-preview')
params.set_param('xas_as_ai_agent.tour_preview_url', 'https://xas-tour-preview.analyticaspace.online')
source._store_tour_draft('Consultar Inventario', steps)
old = source._tour_digest()
source._queue_tour_browser('Revisar Inventario', steps)
assert source._tour_digest() == old
for values in ({'xas_tour_browser_state': 'passed'}, {'xas_tour_browser_signature': old},
               {'xas_tour_browser_report': 'Éxito falsificado'}):
    try:
        source.write(values)
        raise AssertionError('Se falsificó un resultado por escritura pública')
    except AccessError:
        pass
source._browser_write({'xas_tour_browser_state': 'running'})
assert not source._browser_finish({'ok': False, 'evidence': [], 'error': 'Control inexistente'})
assert source.xas_tour_browser_state == 'failed' and source._tour_digest() == old
source._queue_tour_browser('Revisar Inventario', steps)
source._browser_write({'xas_tour_browser_state': 'running'})
source.write({'xas_content': 'Cambió la solución durante la comprobación.'})
assert source.xas_tour_browser_state == 'obsolete'
assert not source._browser_finish({'ok': True, 'evidence': [{'visible': True}]})
assert source._tour_digest() != old and source.xas_tour_id.xas_help_title == 'Consultar Inventario'
source._queue_tour_browser('Revisar Inventario', steps)
source._browser_write({'xas_tour_browser_state': 'running'})
assert not source._browser_finish({'ok': True, 'evidence': []})
assert source.xas_tour_browser_state == 'failed'
source._queue_tour_browser('Revisar Inventario', steps)
source._browser_write({'xas_tour_browser_state': 'running'})
assert source._browser_finish({'ok': True, 'evidence': [{'visible': True}]})
assert source.xas_tour_browser_state == 'passed'
assert source.xas_tour_state == 'pending' and not source.xas_tour_tested
source.xas_tour_id.step_ids.write({'content': 'Paso corregido por una persona.'})
assert source.xas_tour_browser_state == 'obsolete'
print('TOUR_BROWSER_QUEUE_TESTS_OK')
env.cr.rollback()
