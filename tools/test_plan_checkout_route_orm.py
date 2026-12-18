"""Rollback-only ORM regression; provider traffic is mocked throughout."""
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from odoo.exceptions import ValidationError
assert env.cr.dbname == 'ADMIN_TU_ERP'
params=env['ir.config_parameter'].sudo()
params.set_param('xas_tu_erp_administrator.mp_use_sandbox','True')
params.set_param('xas_tu_erp_administrator.mp_test_payer_email','buyer@example.invalid')
plan=env['xas.tuerp.subscription.plan'].create({'name':'QA rollback checkout','xas_code':'qa-'+uuid4().hex,'xas_level':env['xas.tuerp.subscription.plan'].search([],order='xas_level desc',limit=1).xas_level+1,'xas_monthly_price':10,'xas_currency_id':env.ref('base.MXN').id})
suffix=uuid4().hex
instance=env['xas.tuerp.customer.instance'].create({'xas_business_name':'QA rollback checkout','xas_login':'qa-'+suffix,'xas_email':'qa-'+suffix+'@example.invalid','xas_password_hash':'not-a-real-login','xas_database_name':'qa-'+suffix})
fake=instance
txs=env['xas.tuerp.mercado.pago.transaction']
pref={'id':'QA-no-external-payment','collector_id':42,'init_point':'https://www.mercadopago.com.mx/checkout?pref_id=QA','sandbox_init_point':'https://sandbox.mercadopago.com.mx/checkout?pref_id=QA'}
calls=[]
def provider(method,path,**kw):
    calls.append((method,path))
    if method=='GET' and path=='/users/me':return {'id':42,'tags':['test_user']}
    if path=='/checkout/preferences' and method=='POST':return pref
    if path=='/checkout/preferences/'+pref['id'] and method=='GET':return pref
    raise AssertionError((method,path))
with patch('requests.sessions.Session.request',side_effect=AssertionError('No external requests allowed')),patch.object(type(txs),'_configuration',return_value=('APP_USR-test','https://example.invalid')),patch.object(type(txs),'_api_request',side_effect=provider):
    result=txs.create_checkout(fake,{'plan_code':plan.xas_code,'payment_flow':'checkout'})
    assert result['checkout_url']==pref['init_point']
    tx=txs.browse(result['transaction_id'])
    tx.write({'xas_checkout_url':pref['sandbox_init_point']})
    reused=txs.create_checkout(fake,{'plan_code':plan.xas_code,'payment_flow':'checkout'})
    assert reused['transaction_id']==tx.id and reused['checkout_url']==pref['init_point']
    assert calls.count(('POST','/checkout/preferences'))==1
    try:txs.create_checkout(fake,{'plan_code':plan.xas_code,'payment_flow':'subscription'})
    except ValidationError:pass
    else:raise AssertionError('Recurring consent bypassed')
    calls_before=len(calls)
    recurring=txs.create_checkout(fake,{'plan_code':plan.xas_code,'payment_flow':'subscription','recurring_authorized':True})
    assert '/tu-erp/subscription/card?' in recurring['checkout_url']
    assert len(calls)==calls_before
    assert txs.browse(recurring['transaction_id']).xas_status=='pending'
    assert tx.xas_status=='pending'
    tx_id=tx.id
    plan_id=plan.id
env.cr.rollback()
assert not txs.browse(tx_id).exists()
assert not env['xas.tuerp.subscription.plan'].browse(plan_id).exists()
print('PLAN_CHECKOUT_NEW_REUSE_AND_RECURRING_CONSENT_OK_ROLLED_BACK_NO_EXTERNAL_CALLS')
