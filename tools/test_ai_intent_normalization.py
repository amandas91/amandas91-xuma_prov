# Coder: Giovany Villarreal (giv@analytica.space)
"""Prueba aislada de la normalización real, sin proveedor IA ni base de datos."""
import ast
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

source = Path(__file__).resolve().parents[1] / 'xas_as_ai_agent/models/agent.py'
tree = ast.parse(source.read_text())
agent = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Agent')
methods = [node for node in agent.body if isinstance(node, ast.FunctionDef)
           and node.name in ('_tokens', '_intent_tokens', '_equivalent_questions')]
test_class = ast.ClassDef(name='Intent', bases=[], keywords=[], body=methods, decorator_list=[])
module = ast.fix_missing_locations(ast.Module(body=[test_class], type_ignores=[]))
scope = {'re': re, 'unicodedata': unicodedata}
exec(compile(module, str(source), 'exec'), scope)
intent = scope['Intent']()._intent_tokens
assert intent('¿cómo hago una carta porte?') == intent('¿cómo creo una carta porte?')
assert intent('Hola, cómo hacer una carta porte por favor') == intent('crear carta porte')
assert intent('crear carta porte') != intent('cancelar carta porte')
assert intent('crear factura') != intent('crear carta porte')
assert intent('consultar factura') != intent('crear factura')
assert intent('creo cotizaciones') == intent('hago presupuestos')
equivalent = scope['Intent']()._equivalent_questions
assert equivalent('¿Qué datos necesito para crear una carta porte en el módulo de logística?', 'Como crear una carta porte?')
assert equivalent('¿Cuáles son los pasos para registrar un nuevo cliente en el sistema?', 'Cómo puedo crear un cliente?')
assert equivalent('¿Cómo se realiza el timbrado de una factura cuando se cuenta con un PAC?', 'Hola, necesito saber como timbrar una factura?')
assert not equivalent('crear carta porte', 'cancelar carta porte')
assert not equivalent('crear cliente', 'crear proveedor')
assert not equivalent('registrar venta y emitir factura', 'registrar venta')
for wording in ('doy', 'dar', 'das', 'da', 'damos', 'dan', 'dando'):
    assert equivalent(f'Como {wording} de alta un producto?', 'como registrar un producto')
assert equivalent('¿Cómo doy de alta productos?', 'registrar producto')
assert equivalent('¿Cómo puedo DAR DE ALTA un cliente?', 'crear cliente')
assert equivalent('dar  de\n alta un producto', 'crear producto')
for other in ('actualizar precio de producto', 'crear codigo de barras de producto',
              'eliminar producto', 'dar de baja producto', 'crear proveedor',
              'crear producto y emitir factura', 'precio de producto con alta demanda'):
    assert not equivalent('Como doy de alta un producto?', other), other
# También se comprueba el detector completo: sus reglas secundarias no deben
# volver a aceptar coincidencias que sólo comparten el tema general.
source_class = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                    and node.name == 'AgentSource')
source_methods = [node for node in source_class.body if isinstance(node, ast.FunctionDef)
                  and node.name in ('_similar_text', '_is_similar', '_similarity_details')]
source_module = ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name='Similarity', bases=[], keywords=[], body=source_methods, decorator_list=[])], type_ignores=[]))
scope['SequenceMatcher'] = SequenceMatcher
exec(compile(source_module, str(source), 'exec'), scope)
def question_record(question):
    record = scope['Similarity']()
    record.env = {'xas.ai.agent': scope['Intent']()}
    record.ensure_one = lambda: None
    record.name = record.xas_question = question
    record.xas_keywords = record.xas_content = ''
    record.xas_research_state = 'failed'
    return record
signup = question_record('Como doy de alta un producto?')
assert signup._is_similar(question_record('como registrar un producto'))
assert not signup._is_similar(question_record('crear codigo de barras de producto'))
assert not signup._is_similar(question_record('actualizar precio de producto'))
assert signup._similarity_details(question_record('como registrar un producto'))[0] == 100
assert signup._similarity_details(question_record('actualizar precio de producto'))[0] == 0
partial = question_record('crear producto azul grande')
score = partial._similarity_details(question_record('crear producto azul pequeño'))[0]
assert 60 <= score < 100, score
assert score == question_record('crear producto azul pequeño')._similarity_details(partial)[0]
for question in ('crear producto', 'crear codigo de barras de producto', 'borrar proveedor', ''):
    score = signup._similarity_details(question_record(question))[0]
    assert 0 <= score <= 100
    assert signup._is_similar(question_record(question)) == (score > 0)
print('AI_INTENT_NORMALIZATION_OK')
