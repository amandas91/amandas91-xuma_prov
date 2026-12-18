# Coder: Giovany Villarreal (giv@analytica.space)
import ast
from pathlib import Path
import re

path = Path(__file__).resolve().parents[1] / 'xas_as_ai_agent/models/tour_selectors.py'
tree = ast.parse(path.read_text())
nodes = [node for node in tree.body if isinstance(node, (ast.Assign, ast.FunctionDef))]
class UserError(Exception):
    pass
scope = {'re': re, 'UserError': UserError}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), scope)
validate = scope['check_navigation_selector']
validate('.modern_sidebar_item[data-menu="point_of_sale.menu_point_root"]')
validate('[data-menu-xmlid="point_of_sale.menu_pos_payment_method"]')
for selector in ('#app .o_list_button_add',
    '.modern_sidebar_item[data-menu="point_of_sale.menu_pos_payment_method"]',
    '#app .modern_sidebar_item[data-menu="point_of_sale.menu_point_root"]'):
    try:
        validate(selector)
        raise AssertionError('Selector inventado aceptado: ' + selector)
    except UserError:
        pass
print('CANONICAL_SIDEBAR_AND_NO_INVENTED_ROOT_SELECTORS_OK')
