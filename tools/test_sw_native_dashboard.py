"""Verificación de tableros nativos; sin llamadas externas ni cambios permanentes."""
import json
from unittest.mock import patch
from odoo.exceptions import AccessError

assert 'xas.sw.dashboard' not in env
central = env.cr.dbname == 'ADMIN_TU_ERP'
for xmlid, mode in [('xas_sw_cfdi.dashboard_production','production'),('xas_sw_cfdi.dashboard_test','test')]:
    dashboard = env.ref(xmlid)
    assert dashboard._name == 'spreadsheet.dashboard'
    assert dashboard.is_published is central
    assert dashboard.xas_sw_environment == mode
    if central:
        with patch('requests.request', side_effect=AssertionError('No external calls')):
            payload = json.loads(dashboard._get_serialized_readonly_dashboard())
            snapshot = payload['snapshot']
            assert len(snapshot['globalFilters']) == 2
            assert len(snapshot['sheets']) == 5
            assert all(isinstance(v,str) for sheet in snapshot['sheets'] for v in sheet['cells'].values())
            assert snapshot['pivots']['1']['model'] == 'xas.sw.wallet'
            assert ['xas_environment','=',mode] in snapshot['pivots']['1']['domain']
            assert any(c[0] == 'create_date' for c in snapshot['pivots']['7']['domain'])
            config = next(s for s in snapshot['sheets'] if s['id']=='sw_config')
            assert {'don-gio','tiendilex','xas-tour-preview'} <= set(config['cells'].values())
            assert 'key_password' not in str(config) and 'pac_token' not in str(config)
            wallets = env['xas.sw.wallet'].search([('xas_environment','=',mode)])
            for wallet in wallets:
                assert wallet.xas_net_credited == wallet.xas_balance + wallet.xas_reserved + wallet.xas_consumed
            summary = snapshot['sheets'][0]
            assert any(f['data']['type']=='gauge' for f in summary['figures'])
            assert any(f['data']['type']=='odoo_bar' for f in summary['figures'])
        user = env['res.users'].search([('share','=',False)]).filtered(lambda u:not u.has_group('base.group_system'))[:1]
        if user:
            try:
                dashboard.with_user(user)._get_serialized_readonly_dashboard()
                raise AssertionError('Non-admin allowed')
            except AccessError:
                pass
    else:
        try:
            dashboard._get_serialized_readonly_dashboard()
            raise AssertionError('Client database allowed')
        except AccessError:
            pass
assert env.ref('xas_sw_cfdi.menu_dashboard').id in env['ir.ui.menu']._visible_menu_ids() if central else env.ref('xas_sw_cfdi.menu_dashboard').id not in env['ir.ui.menu']._visible_menu_ids()
assert not env.ref('xas_sw_cfdi.dashboard_form',raise_if_not_found=False)
assert not env.ref('xas_sw_cfdi.action_dashboard',raise_if_not_found=False)
env.cr.rollback()
print('NATIVE_SW_DASHBOARDS_NO_CUSTOM_MODEL_BOTH_ENVIRONMENTS_ACCESS_OK', env.cr.dbname)
