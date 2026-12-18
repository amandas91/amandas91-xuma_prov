"""Regresión con commits reales y API SW simulada, sólo en copia desechable."""
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import requests
from odoo.exceptions import UserError

assert env.cr.dbname.startswith('CODEX_TEST_SW_DELIVERY')
env.cr.execute('UPDATE ir_cron SET active=false')
params=env['ir.config_parameter'].sudo()
params.set_param('xas_sw_cfdi.central_db',env.cr.dbname)
params.set_param('xas_sw_cfdi.test.token','test-dealer')
env.cr.execute('TRUNCATE xas_sw_child_account,xas_sw_order,xas_sw_stamp,xas_sw_wallet,xas_sw_ledger,xas_sw_stock RESTART IDENTITY CASCADE')
env.invalidate_all()
stock=env['xas.sw.stock']._locked('test');stock._change(xas_purchased=1000)
wallet=env['xas.sw.wallet']._get(env.cr.dbname,'EKU9003173C9','test')
child=env['xas.sw.child.account']._create_internal({'xas_wallet_id':wallet.id,'xas_name':'Prueba',
    'xas_email':'prueba@example.invalid','xas_user_id':str(uuid4()),'xas_state':'ready'})
plan=env['xas.sw.plan'].search([],limit=1)
uid=child.xas_user_id
remote={uid:0};posts=[];lose=[False];get_fail=[False]
def request(method,url,**kw):
    assert url.startswith('https://api.test.sw.com.mx/management/v2/api/')
    if method=='GET':
        if get_fail[0]:raise requests.ConnectionError('simulado')
        data={'idUser':uid,'isUnlimited':False,'stampsBalance':remote[uid]}
        if url.endswith('/api/users/balance'):data={'isUnlimited':False,'stampsBalance':10000}
    elif method=='POST':
        quantity=kw['json']['stamps'];posts.append((quantity,kw['json']['comment']))
        remote[uid]+=quantity
        if lose[0]:raise requests.Timeout('simulado')
        data=remote[uid]
    else:raise AssertionError('Método no esperado')
    return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'status':'success','data':data})
def order(number):
    return env['xas.sw.order']._create_internal({'xas_wallet_id':wallet.id,'xas_plan_id':plan.id,
        'xas_reference':'PRUEBA-'+str(number),'xas_quantity':10,'xas_amount':100,
        'xas_currency_id':env.ref('base.MXN').id,'xas_collector':'123','xas_sandbox':True,
        'xas_payment_id':str(90000+number),'xas_state':'paid_waiting_stock'})
env.cr.commit()
with patch('requests.request',side_effect=request):
    first=order(1);first._credit()
    assert first.xas_sw_delivery_state=='pending' and not posts
    env.cr.commit();env.invalidate_all()
    assert first.xas_sw_delivery_state=='done' and len(posts)==1 and posts[0][0]==10
    assert wallet.xas_balance==10 and remote[uid]==10
    first._credit();env.cr.commit();first.action_deliver_sw();env.invalidate_all()
    assert len(posts)==1 and wallet.xas_balance==10
    print('BOLSA_COMPLETA_POSTCOMMIT_PAGO_REPETIDO_SIN_DOBLE_CREDITO_O_ABONO_OK')
    rollback_order=order(2);env.cr.commit();rollback_order._credit();env.cr.rollback();env.invalidate_all()
    assert rollback_order.xas_state=='paid_waiting_stock' and len(posts)==1
    print('ROLLBACK_DEL_PAGO_NO_ABONA_SW_OK')
    get_fail[0]=True
    before=len(posts);retry=order(3);retry._credit();env.cr.commit();env.invalidate_all()
    assert retry.xas_sw_delivery_state=='pending' and len(posts)==before
    get_fail[0]=False;retry.action_deliver_sw();env.invalidate_all()
    assert retry.xas_sw_delivery_state=='done' and len(posts)==before+1
    print('ERROR_ANTES_DEL_ENVIO_REINTENTO_SEGURO_OK')
    lose[0]=True
    uncertain=order(4);uncertain._credit();env.cr.commit();env.invalidate_all()
    assert uncertain.xas_sw_delivery_state=='uncertain' and child.xas_funding_pending
    before=len(posts);uncertain.action_deliver_sw();env.invalidate_all()
    assert len(posts)==before
    try:child._ensure_stamp_balance()
    except UserError:pass
    else:raise AssertionError('No debe permitir abonos adicionales mientras se concilia')
    print('TIMEOUT_TRAS_ABONO_NO_REENVIA_NI_FONDEA_UN_TIMBRE_EXTRA_OK')
    blocked=order(5);blocked._credit();env.cr.commit();env.invalidate_all()
    assert blocked.xas_sw_delivery_state=='pending' and len(posts)==before
    print('OTRA_BOLSA_ESPERA_CONCILIACION_DE_LA_MISMA_CUENTA_OK')
print('SW_BULK_DELIVERY_ORM_OK_NO_EXTERNAL_CALLS')
