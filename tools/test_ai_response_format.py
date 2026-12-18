# Coder: Giovany Villarreal (giv@analytica.space)
# Pruebas de las funciones reales, sin base de datos ni llamadas externas.
import ast
import json
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]
scope = {'json': json, 're': re, 'UserError': type('UserError', (Exception,), {})}
helpers = ast.parse((root / 'xas_as_ai_agent/models/ai_responses.py').read_text())
nodes = [n for n in helpers.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))]
exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), 'ai_responses', 'exec'), scope)
parse = scope['parse_list_response']
Error = scope['ResponseFormatError']
assert parse('```json\n{"questions":["¿Cómo creo un cliente?"]}\n```', 'questions', str)['questions']
for text, key, kind in [('{"questions":["incompleta"', 'questions', str),
                         ('{"ids":[true]}', 'ids', int),
                         ('{"questions":"texto"}', 'questions', str),
                         ('{"other":[]}', 'questions', str)]:
    try:
        parse(text, key, kind)
    except Error:
        pass
    else:
        raise AssertionError('Formato inválido aceptado')
tree = ast.parse((root / 'xas_as_ai_agent/models/agent.py').read_text())
agent = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Agent')
method = next(n for n in agent.body if isinstance(n, ast.FunctionDef) and n.name == '_complete_json')
node = ast.ClassDef(name='TestAgent', bases=[], keywords=[], body=[method], decorator_list=[])
exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'agent', 'exec'), scope)
instance = scope['TestAgent']()
calls = []
responses = iter(['{"questions":[', '{"questions":["¿Cómo creo un cliente?"]}'])
def complete(*args, **kwargs):
    calls.append(kwargs)
    return next(responses)
instance._complete = complete
assert instance._complete_json('JSON', 'prueba', 'questions')['questions']
assert len(calls) == 2 and all(c['json_mode'] for c in calls)
calls.clear()
instance._complete = lambda *args, **kwargs: (calls.append(kwargs) or '{"questions":[')
try:
    instance._complete_json('JSON', 'prueba', 'questions')
except Error:
    pass
else:
    raise AssertionError('Se aceptó una respuesta incompleta tras el reintento')
assert len(calls) == 2
calls.clear()
provider_error = scope['ProviderError']('quota', 'Límite de consultas del proveedor.')
def limited(*args, **kwargs):
    calls.append(kwargs)
    raise provider_error
instance._complete = limited
try:
    instance._complete_json('JSON', 'prueba', 'questions')
except scope['ProviderError']:
    pass
else:
    raise AssertionError('Cuota ignorada')
assert len(calls) == 1
assert scope['failure_message'](provider_error) == 'Límite de consultas del proveedor.'
print('AI_JSON_VALIDATION_RETRY_AND_FAILURE_CAUSES_OK')
