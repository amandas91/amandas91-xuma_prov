"""Política cerrada del navegador de comprobación. Sin dependencias de Odoo."""
import json
import re
from urllib.parse import urlsplit

READ_METHODS = frozenset({'read', 'web_read', 'search_read', 'web_search_read', 'search_count',
    'name_search', 'get_views', 'get_view', 'fields_get', 'default_get', 'onchange',
    'web_read_group', 'read_group', 'formatted_read_group', 'search_panel_select_range',
    'search_panel_select_multi_range', 'has_group', 'has_access', 'check_access_rights',
    'get_metadata', 'get_property_definition', 'get_import_templates'})
EXTRA_READS = frozenset({('res.users', 'get_preferences'),
    ('home.dashboard', 'get_home_kpis'), ('initial.config.wizard', 'check_config_done'),
    ('xas.user.connection', 'get_current_plan'),
    ('xas.user.connection', 'get_session_inactivity_minutes'),
    ('xas.tuerp.certificate.setup.wizard', 'get_certificate_status'),
    ('ir.ui.menu', 'load_menus'), ('ir.ui.menu', 'get_user_roots'),
    ('ir.filters', 'get_filters'), ('web_tour.tour', 'get_tour_json_by_name'),
    ('xas.ai.agent', 'conversation_notifications'), ('xas.ai.agent', 'tickets')})
ROOTS = frozenset({'sale.sale_menu_root', 'purchase.menu_purchase_root',
    'point_of_sale.menu_point_root', 'account.menu_finance', 'stock.menu_stock_root'})
NEW = {'.o_list_button_add', '.o-kanban-button-new', '.o_list_button_add, .o-kanban-button-new'}


def selector_kind(selector):
    if selector in NEW:
        return 'new'
    field = re.fullmatch(r'\.o_form_view \.o_field_widget\[name="([a-zA-Z_][a-zA-Z0-9_]*)"\]', selector)
    if field:
        return 'field'
    root = re.fullmatch(r'\.modern_sidebar_item\[data-menu="([\w.]+)"\]', selector)
    if root and root[1] in ROOTS:
        return 'menu'
    if re.fullmatch(r'\[data-menu-xmlid="[a-zA-Z0-9_.]+"\]', selector):
        return 'menu'
    raise ValueError('Selector fuera de los controles de navegación/campos permitidos.')


def allow_request(url, method, body, origin, login_url):
    target, base = urlsplit(url), urlsplit(origin)
    if (target.scheme, target.netloc) != (base.scheme, base.netloc):
        return False
    path = target.path
    if method == 'GET':
        return (url == login_url or path in {'/web', '/odoo', '/tu_erp', '/tu-erp/tour-validation',
                '/web/image', '/bus/websocket_worker_bundle'}
            or bool(re.fullmatch(r'/(?:tu_erp|odoo)/action-\d+', path))
            or path.startswith(('/web/assets/', '/web/static/', '/web/image/', '/web/content/',
                '/web/webclient/', '/web/bundle/', '/web_tour/static/'))
            or bool(re.fullmatch(r'/[a-zA-Z0-9_]+/static/.*', path)))
    if method != 'POST':
        return False
    try:
        params = json.loads(body or '{}').get('params', {})
    except (ValueError, AttributeError):
        return False
    if path.startswith('/web/dataset/call_kw/'):
        model, action = params.get('model'), params.get('method')
        return (isinstance(model, str) and bool(re.fullmatch(r'[a-zA-Z0-9_.]+', model))
            and (action in READ_METHODS or (model, action) in EXTRA_READS))
    # /mail/data está declarado readonly=True por el controlador nativo; /mail/action NO.
    return path in {'/web/action/load', '/web/session/get_session_info', '/web/webclient/version_info', '/mail/data'}
