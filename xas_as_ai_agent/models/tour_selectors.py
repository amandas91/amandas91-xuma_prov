# Coder: Giovany Villarreal (giv@analytica.space)
import re
from odoo.exceptions import UserError

HELP_SIDEBAR_MENUS = frozenset(('sale.sale_menu_root', 'purchase.menu_purchase_root',
    'point_of_sale.menu_point_root', 'account.menu_finance', 'stock.menu_stock_root'))
HELP_NEW_SELECTOR = '.o_list_button_add, .o-kanban-button-new'


def check_navigation_selector(selector):
    if re.search(r'#app\b', selector):
        raise UserError('El contenedor #app no pertenece a esta pantalla de TU ERP. Retira ese prefijo.')
    for xmlid in re.findall(r'\[data-menu=[\"\x27]([^\"\x27]+)', selector):
        expected = '.modern_sidebar_item[data-menu="%s"]' % xmlid
        if xmlid not in HELP_SIDEBAR_MENUS or selector != expected:
            raise UserError('Ese menú no es un acceso lateral. Incluye primero el acceso de su aplicación '
                            'y después los menús internos correspondientes.')
