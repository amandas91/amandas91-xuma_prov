# Coder: Giovany Villarreal (giv@analytica.space)
import ast
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

source = Path(__file__).resolve().parents[1] / 'xas_as_ai_agent/models/faq_generator.py'
tree = ast.parse(source.read_text())
function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == '_cdmx_display')
scope = {'datetime': datetime, 'timezone': timezone, 'ZoneInfo': ZoneInfo}
exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])), str(source), 'exec'), scope)
display = scope['_cdmx_display']
assert display('2026-10-12 20:07:27') == '12/10/2026 14:07:27'
assert display('2026-10-13 08:07:27') == '13/10/2026 02:07:27'
assert display(datetime(2026, 10, 12, 20, 7, 27, tzinfo=timezone.utc)) == '12/10/2026 14:07:27'
assert display(False) is False
assert display('invalid') is False
print('FAQ_CDMX_DISPLAY_OK')
