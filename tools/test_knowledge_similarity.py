# Coder: Giovany Villarreal (giv@analytica.space)
# Prueba aislada; no deja aprobaciones ni elimina registros de producción.
from odoo.exceptions import UserError, AccessError
assert env.cr.dbname.startswith('xas_similarity_test_')
Source = env['xas.ai.source']
def make(name, question, content):
    return Source.create({'name':name,'xas_question':question,'xas_content':content,'xas_kind':'2_other'})
a=make('Cotización de venta especial','Crear cotización de venta especial','Abre Ventas y crea la cotización especial.')
b=make('Presupuesto de venta especial','Crear presupuesto de venta especial','Abre Ventas y crea el presupuesto especial.')
c=make('Alta de producto en almacén','Registrar producto en almacén','Abre Inventario y registra el producto.')
b._review('approved')
assert b.id in a._find_similar().ids and c.id not in a._find_similar().ids
assert b.id in a.xas_similar_ids.ids and a.xas_similar_count
result=a.action_approve()
assert isinstance(result,dict) and a.xas_state=='pending'
wizard=env[result['res_model']].browse(result['res_id'])
assert wizard.xas_decision=='keep'
wizard.action_confirm()
assert a.xas_state=='approved' and b.exists() and a.xas_approved_by==env.user
# Incluye rechazados y archivados, sin incluir el registro principal.
b.action_reject(); b.active=False
assert b.id in a._find_similar().ids and a.id not in a._find_similar().ids
# Cambiar el contenido después de abrir la decisión obliga a revisar de nuevo.
a.action_pending(); result=a.action_approve(); stale=env[result['res_model']].browse(result['res_id'])
b.write({'xas_content':'La solución fue modificada.'})
try:
    with env.cr.savepoint():
        stale.action_confirm()
        raise AssertionError('Se aprobó una revisión obsoleta')
except UserError:
    pass
assert a.xas_state=='pending' and b.exists()
# La eliminación es explícita y se limita a las coincidencias mostradas.
result=a.action_approve(); wizard=env[result['res_model']].browse(result['res_id'])
shown=set(wizard.xas_similar_ids.ids)
assert b.id in shown and c.id not in shown
wizard.xas_decision='delete'; wizard.action_confirm()
assert a.xas_state=='approved' and not b.exists() and c.exists()
# Dos investigaciones diferentes no coinciden sólo por el texto provisional.
x=Source.create({'name':'Impuestos internacionales','xas_question':'Impuestos internacionales',
    'xas_content':'Investigación pendiente. Este contenido no está aprobado para responder.',
    'xas_origin':'ai','xas_research_state':'queued'})
y=Source.create({'name':'Inventario negativo','xas_question':'Inventario negativo',
    'xas_content':x.xas_content,'xas_origin':'ai','xas_research_state':'queued'})
assert y.id not in x._find_similar().ids
# Regresión del caso reportado: misma intención, distinta expresión de alta.
product=make('como registrar un producto','como registrar un producto','Abre Inventario para registrar el producto.')
signup=Source.create({'name':'Como doy de alta un producto?',
    'xas_question':'Como doy de alta un producto?', 'xas_origin':'ai',
    'xas_research_state':'failed', 'xas_content':'Investigación pendiente.'})
price=make('Actualizar precio del producto','Actualizar precio del producto','Modifica su precio.')
barcode=make('Crear código de barras de producto','Crear código de barras de producto','Asigna el código de barras.')
assert product.id in signup._find_similar().ids
assert signup.id in product._find_similar().ids
assert product.id in signup.xas_similar_ids.ids and signup.xas_similar_count >= 1
assert not ({price.id, barcode.id} & set(signup._find_similar().ids))
# Porcentaje por pareja, sin contaminar la caché entre preguntas abiertas.
assert product.xas_similarity_percentage == 0
assert product.with_context(xas_similarity_source_id=signup.id).xas_similarity_percentage == 100
assert product.with_context(xas_similarity_source_id=price.id).xas_similarity_percentage == 0
assert product.with_context(xas_similarity_source_id=signup.id).xas_similarity_percentage == 100
assert product.with_context(xas_similarity_source_id=signup.id).xas_similarity_reason
base=make('Crear ztest producto azul grande','Crear ztest producto azul grande','Solución principal ztest.')
partial=make('Crear ztest producto azul pequeño','Crear ztest producto azul pequeño','Solución alternativa pequeña.')
exact=make('Registrar ztest producto azul grande','Registrar ztest producto azul grande','Solución equivalente grande.')
assert 0 < partial.with_context(xas_similarity_source_id=base.id).xas_similarity_percentage < 100
assert exact.with_context(xas_similarity_source_id=base.id).xas_similarity_percentage == 100
spec={'name': {}, 'xas_similar_ids': {'order': 'id asc', 'context': {
    'active_test': False, 'xas_similarity_source_id': base.id}, 'fields': {
        'name': {}, 'xas_similarity_percentage': {}, 'xas_similarity_reason': {}}}}
data=base.web_read(spec)[0]['xas_similar_ids']
scores=[item['xas_similarity_percentage'] for item in data]
assert scores == sorted(scores, reverse=True), data
ids=[item['id'] for item in data]
assert ids.index(exact.id) < ids.index(partial.id)
result=base.action_approve()
review=env[result['res_model']].browse(result['res_id'])
display_spec={'xas_similar_display_ids': dict(spec['xas_similar_ids'])}
review_data=review.web_read(display_spec)[0]['xas_similar_display_ids']
assert [item['id'] for item in review_data] == ids
assert review.xas_similar_display_ids.ids == base._find_similar().ids
assert base.xas_state == 'pending'
assert 'order' in spec['xas_similar_ids']  # No modifica la petición original.
# Primera carga del cliente: contexto parcial, ausente o incorrecto.
for context in ({}, {'xas_similarity_source_id': False}, {'xas_similarity_source_id': price.id}):
    initial={'xas_similar_ids': dict(spec['xas_similar_ids'], context=context)}
    initial_rows=base.web_read(initial)[0]['xas_similar_ids']
    assert {item['id']:item['xas_similarity_percentage'] for item in initial_rows}[exact.id] == 100
    wizard_initial={'xas_similar_display_ids': dict(spec['xas_similar_ids'], context=context)}
    wizard_rows=review.web_read(wizard_initial)[0]['xas_similar_display_ids']
    assert {item['id']:item['xas_similarity_percentage'] for item in wizard_rows}[exact.id] == 100
multi=(base | partial).web_read({'xas_similar_ids': dict(spec['xas_similar_ids'], context={})})
assert multi[0]['xas_similar_ids'] != multi[1]['xas_similar_ids']
# No permite alterar la lista del diálogo para borrar un registro ajeno.
try:
    with env.cr.savepoint():
        wizard.write({'xas_similar_ids':[(6,0,[c.id])]})
        raise AssertionError('Se pudo alterar el destino de eliminación')
except AccessError:
    pass
env.cr.rollback()
print('KNOWLEDGE_SIMILARITY_AND_REVIEW_OK')
