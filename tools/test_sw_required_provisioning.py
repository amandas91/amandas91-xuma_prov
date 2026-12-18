"""Regresión estática: las dos rutas de aprovisionamiento exigen timbres SW."""
import ast
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
manifest = ast.literal_eval((root / 'xas_sw_cfdi/__manifest__.py').read_text())
assert manifest['auto_install'] is False
assert 'xas_tu_erp_base' not in manifest['depends']
assert 'xas_home_dashboard' not in manifest['depends']
client = ast.literal_eval((root / 'xas_sw_cfdi_client/__manifest__.py').read_text())
assert client['auto_install'] == ['xas_tu_erp_base']
assert set(client['depends']) == {'xas_sw_cfdi', 'xas_tu_erp_base'}
base_manifest = ast.literal_eval((root / 'xas_tu_erp_base/__manifest__.py').read_text())
assert 'xas_sw_cfdi' not in base_manifest['depends'], 'No introducir dependencia circular'
repair = ast.parse((root / 'xas_tu_erp_administrator/models/customer_instance.py').read_text())
required = [ast.literal_eval(node.value) for node in ast.walk(repair)
    if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
        and target.id == 'required_modules' for target in node.targets)]
assert required and all('xas_sw_cfdi' in modules for modules in required)
assert all('xas_sw_cfdi_client' in modules for modules in required)
if len(sys.argv) > 1:
    application = ast.parse(Path(sys.argv[1]).read_text())
    installs = [ast.literal_eval(node.value) for node in application.body
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
            and target.id == 'MODULES_TO_INSTALL' for target in node.targets)]
    assert len(installs) == 1 and installs[0].index('xas_tu_erp_base') < installs[0].index('xas_sw_cfdi')
    assert installs[0].index('xas_sw_cfdi') < installs[0].index('xas_sw_cfdi_client')
print('SW_REQUIRED_PROVISIONING_LISTS_AND_NO_CIRCULAR_DEPENDENCY_OK')
