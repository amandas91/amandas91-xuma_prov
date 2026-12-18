"""Validar separación de ajustes y guardas del servidor, sin cambios persistentes."""
import os
import re
from pathlib import Path
from lxml import etree
from odoo.exceptions import AccessError
from odoo.addons.xas_sw_cfdi.models.inventory import central_only

assert env.cr.dbname in ('ADMIN_TU_ERP', 'don-gio', 'tiendilex', 'xas-tour-preview')
central = env.cr.dbname == 'ADMIN_TU_ERP'
assert env['res.config.settings'].new({}).xas_sw_is_central is central
if not central:
    try:
        central_only(env)
        raise AssertionError('Se permitió operar como administradora desde cliente')
    except AccessError:
        pass
root = Path(os.environ.get('SW_UI_SOURCE_ROOT', '/opt/odoo/odoo19/tuerp'))
targets = [('xas_sw_cfdi', 'views/views.xml', 'settings_view'),
           ('xas_sw_cfdi', 'views/demo.xml', 'settings_demo')]
if not central:
    targets += [('xas_sw_cfdi_client', 'views/client.xml', 'client_settings'),
                ('xas_sw_cfdi_client', 'views/demo.xml', 'settings_demo')]
for module, filename, name in targets:
    tree = etree.parse(str(root / module / filename))
    node = tree.xpath("//record[@id='%s']/field[@name='arch']" % name)[0]
    view = env.ref(module + '.' + name)
    arch = ''.join(etree.tostring(child, encoding='unicode') for child in node)
    arch = re.sub(r'%\(([^)]+)\)d', lambda match: str(env.ref(
        match[1] if '.' in match[1] else module + '.' + match[1]).id), arch)
    view.arch_db = arch
    view._check_xml()
tree = etree.fromstring(env['res.config.settings'].get_view(view_type='form')['arch'])
assert tree.xpath("//block[@title='Cuenta central SW'][@invisible='not xas_sw_is_central']")
if not central:
    assert tree.xpath("//block[@title='Servicio de timbres TU ERP'][@invisible='xas_sw_is_central']//field[@name='xas_sw_enabled']")
    assert tree.xpath("//block[@invisible='xas_sw_is_central']//button[@name='action_sw_demo_test']")
env.cr.rollback()
print('SW_SETTINGS_SCOPE_NATIVE_VIEWS_AND_SERVER_GUARDS_OK', env.cr.dbname)
