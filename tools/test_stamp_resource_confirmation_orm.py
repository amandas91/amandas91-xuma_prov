"""Rollback-only funding/confirmation regression; never contacts MP or SW."""
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import ExitStack
from odoo import api, SUPERUSER_ID
from odoo.exceptions import RedirectWarning
from odoo.modules.registry import Registry

broker=env['xas.sw.broker']
mro=type(broker).__mro__
owner=next(c for c in mro if c.__module__.endswith('xas_app_credits.models.stamping') and '_stamp' in c.__dict__)
parent=next(c for c in mro[mro.index(owner)+1:] if '_stamp' in c.__dict__)
wallet=SimpleNamespace(id=1,xas_balance=2,xas_environment='test',xas_rfc='EKU9003173C9',xas_blocked=False)
quote={'token':'QA-no-provider','key':'account.move:1','units':3,'action':'Timbrado CFDI'}
with ExitStack() as stack:
    stack.enter_context(patch('requests.sessions.Session.request',side_effect=AssertionError('No external requests')))
    stack.enter_context(patch.object(type(broker),'_wallet',return_value=wallet))
    stack.enter_context(patch.object(type(env['xas.sw.stamp']),'search',return_value=env['xas.sw.stamp']))
    send=stack.enter_context(patch.object(parent,'_stamp',return_value={'uuid':'QA-no-provider'}))
    stack.enter_context(patch.object(type(env['xas.app.credit.tariff']),'search',return_value=SimpleNamespace(units=3)))
    stack.enter_context(patch.object(type(env['xas.app.credit.wallet']),'_locked',return_value=SimpleNamespace(balance=20,blocked=False)))
    stack.enter_context(patch.object(type(env['xas.app.credit.use']),'_quote',return_value=quote))
    args=(env.cr.dbname,wallet.xas_rfc,'account.move:1','QA',b'not-submitted',True)
    assert broker._stamp(*args)['package_confirmation']['available']==2
    assert not send.called
    assert broker._stamp(*args,package_confirmed=True)['uuid']
    send.reset_mock()
    selected = broker._stamp(*args, test_funding='credits')
    assert selected['credit_confirmation']['test_funding_selected'] and not send.called
    wallet.xas_balance=0
    from odoo.exceptions import UserError
    try:broker._stamp(*args, test_funding='stamps')
    except UserError:pass
    else:raise AssertionError('Test stamps switched funding without consent')
    result=broker._stamp(*args,package_confirmed=True)
    assert result['credit_confirmation']['units']==3 and not send.called
    # An expired/missing credit token cannot submit, even with package consent.
    assert broker._stamp(*args)['credit_confirmation']['token']==quote['token']

# With stamps still available, a confirmed explicit test-credit choice must
# reach the credit entitlement and credit preparation paths, never the package.
from odoo.exceptions import UserError
forced = broker.with_context(xas_credit_force_test_funding=True)
wallet.xas_balance = 5
with patch.object(type(broker), '_credit_entitlement', return_value=True) as credit_check:
    forced._check_stamp_entitlement(wallet)
    assert credit_check.called
    with patch.object(type(env['xas.sw.stock']), '_locked', return_value=SimpleNamespace(xas_available=0)):
        try:forced._prepare_stamp_job(wallet, SimpleNamespace(_service=lambda: True), 'QA', 'QA', 'digest', 'seal')
        except UserError:pass
        else:raise AssertionError('Expected stock guard on the credit preparation path')

wizard=env['xas.app.credit.confirm']
view=wizard.get_view(env.ref('xas_app_credits.confirm_credits_form').id,'form')
assert all(name in view['arch'] for name in ['funding','stamp_quantity','stamp_available','units'])
assert 'Utilizar timbre y continuar' in view['arch'] and 'Confirmar consumo y timbrar' in view['arch']
if 'xas.sw.client' in env:
    invoice_view = env['account.move'].get_view(env.ref('account.view_move_form').id, 'form')
    assert 'xas_sw_test_funding' in invoice_view['arch']
    assert 'xas_sw_test_credit_choice' in invoice_view['arch']
    central_db=env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db','ADMIN_TU_ERP')
    with Registry(central_db).cursor() as cursor:
        central=api.Environment(cursor,SUPERUSER_ID,{})
        central_type=type(central['xas.sw.broker'])
        for key,payload,funding in [('package_confirmation',{'key':'account.move:1','quantity':1,'available':2},'stamps'),('credit_confirmation',quote,'credits')]:
            with patch('requests.sessions.Session.request',side_effect=AssertionError('No external requests')),patch('odoo.addons.xas_sw_cfdi_client.models.client.managed',return_value=True),patch('odoo.addons.xas_sw_cfdi_client.models.client.normalize_rfc',return_value='EKU9003173C9'),patch.object(central_type,'_stamp',return_value={key:payload}):
                try:env['xas.sw.client']._call('stamp',env.company,key='account.move:1',company='QA',xml=b'not-submitted',sandbox=True)
                except RedirectWarning as warning:
                    assert warning.args[3]['default_funding']==funding
                    assert warning.args[3]['default_units']==(0 if funding=='stamps' else 3)
                else:raise AssertionError('No confirmation presented')
env.cr.rollback()
print('STAMP_RESOURCE_PRIORITY_EXHAUSTION_AND_CLIENT_CONFIRMATIONS_OK_NO_PROVIDER_CALLS',env.cr.dbname)
