"""Catálogo sin activar compras: lectura central y cambios locales con rollback."""
from pathlib import Path
import os
from unittest.mock import patch
from lxml import etree
from odoo import api, SUPERUSER_ID
from odoo.modules.registry import Registry
from odoo.exceptions import UserError

assert env.cr.dbname == 'don-gio'
root = Path(os.environ.get('SW_UI_SOURCE_ROOT', '/opt/odoo/odoo19/tuerp'))
with patch('requests.sessions.Session.request', side_effect=AssertionError('No llamar a MP ni al PAC')):
    env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.enabled', 'False')
    with Registry('ADMIN_TU_ERP').cursor() as central_cr:
        central = api.Environment(central_cr, SUPERUSER_ID, {})
        before = central['xas.sw.wallet'].search_count([])
        offers = central['xas.sw.broker']._offers('don-gio')
        assert len(offers['plans']) >= 3 and any('$1,000.00 MXN' in label for _, label in offers['plans'])
        assert central['xas.sw.wallet'].search_count([]) == before
        with patch.object(type(central['xas.sw.broker']), '_environment', return_value='production'):
            assert not central['xas.sw.broker']._offers('don-gio')['plans'], 'No ofrecer bolsas demo en producción'
    wizard = env['xas.sw.purchase.wizard'].new({'xas_company_id': env.company.id})
    assert len(wizard._plans()) == len(offers['plans'])
    assert wizard.xas_has_offers and not wizard.xas_enabled and not wizard.xas_can_purchase
    assert not wizard.xas_shared_rfc and not wizard.xas_multi_company
    assert wizard.xas_environment == 'Pruebas'
    assert 'compras acreditadas' in wizard.xas_history_html
    try:
        env['xas.sw.client']._call('purchase', env.company, plan_id=offers['plans'][0][0])
        raise AssertionError('Se permitió comprar sin habilitar la integración')
    except UserError:
        pass
    for filename, names in [('client.xml', ['purchase_form']), ('demo.xml', ['purchase_demo'])]:
        tree = etree.parse(str(root / 'xas_sw_cfdi_client/views' / filename))
        for name in names:
            node = tree.xpath("//record[@id='%s']/field[@name='arch']" % name)[0]
            arch = ''.join(etree.tostring(child, encoding='unicode') for child in node)
            view = env.ref('xas_sw_cfdi_client.' + name)
            view.arch_db = arch
            view._check_xml()
    arch = env['xas.sw.purchase.wizard'].get_view(view_id=env.ref('xas_sw_cfdi_client.purchase_form').id)['arch']
    assert 'widget="radio"' in arch and 'Historial de timbres' in arch and 'xas_sw_wallet' in arch
    assert 'xas_shared_rfc' in arch and '<notebook' not in arch
env.cr.rollback()
print('SW_OFFERS_VISIBLE_WHILE_DISABLED_NO_WALLET_CREATED_PURCHASE_BLOCKED_NATIVE_VIEW_OK')
