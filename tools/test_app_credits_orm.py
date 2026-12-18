"""Disposable central DB only. All provider network traffic is forbidden."""
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from odoo import api, SUPERUSER_ID
from odoo.exceptions import UserError, AccessError
from odoo.modules.registry import Registry
from odoo.addons.xas_sw_cfdi.models.broker import pac_registry
from odoo.addons.xas_app_credits import post_init_hook
assert env.cr.dbname=='xas_app_credits_qa'
env.cr.execute('TRUNCATE xas_app_credit_quote, xas_app_credit_policy, xas_app_credit_order, xas_app_credit_use, xas_app_credit_ledger, xas_app_credit_wallet, xas_sw_stamp, xas_sw_ledger, xas_sw_order, xas_sw_child_account, xas_sw_wallet, xas_sw_stock RESTART IDENTITY CASCADE')
env.invalidate_all()
params=env['ir.config_parameter'].sudo()
params.set_param('xas_sw_cfdi.central_db',env.cr.dbname)
params.set_param('xas_sw_cfdi.environment','test')
post_init_hook(env)
env['xas.app.credit.tariff'].search([('code','=','cfdi.stamp')]).write({'units':1})
env.cr.execute('UPDATE ir_cron SET active=false');env.cr.commit()
network=patch('requests.sessions.Session.request',side_effect=AssertionError('External network forbidden'))
network.start()
wallets=env['xas.app.credit.wallet'];uses=env['xas.app.credit.use'];orders=env['xas.app.credit.order'];mp=env['xas.sw.order']
wallet=wallets._locked(env.cr.dbname,'test')
production=wallets._locked(env.cr.dbname,'production')
wallet._move('QA:initial','credit',12,note='Isolated QA opening credits')
wallet._move('QA:initial','credit',12,note='Idempotent retry')
assert wallet.balance==12 and production.balance==0
for fn in (lambda:wallet.write({'balance':999}),lambda:wallet.unlink(),lambda:env['xas.app.credit.ledger'].create({'units':999})):
    try:fn()
    except AccessError:pass
    else:raise AssertionError('Public balance mutation allowed')
use=uses._reserve(env.cr.dbname,'test','cfdi.stamp','QA:generic','QA user','QA company')
assert (wallet.balance,wallet.reserved)==(11,1)
assert uses._reserve(env.cr.dbname,'test','cfdi.stamp','QA:generic')==use
use._settle('consume','QA-result');use._settle('consume','QA-result')
assert (wallet.balance,wallet.reserved,wallet.consumed)==(11,0,1)
try:use._settle('release')
except UserError:pass
else:raise AssertionError('Consumed credits refunded')
release=uses._reserve(env.cr.dbname,'test','cfdi.stamp','QA:refund')
release._settle('release');release._settle('release')
assert (wallet.balance,wallet.reserved)==(11,0)
with env.cr.savepoint():
    try:wallet._move('QA:overdraft','debit',1000)
    except UserError:pass
    else:raise AssertionError('Overdraft allowed')
# Purchase price and quantity are immutable snapshots, never copied from return URL.
package=env['xas.app.credit.package'].search([],limit=1)
config=('TEST-FAKE','https://example.invalid','42',True)
pref={'id':'QA-pref','sandbox_init_point':'https://sandbox.mercadopago.com.mx/test'}
with patch.object(type(mp),'_configuration',return_value=config),patch.object(type(mp),'_request',return_value=pref):
    checkout=orders._checkout(wallet,package)
assert checkout['target']=='new'
order=orders.search([('wallet_id','=',wallet.id)],limit=1)
payment=dict(id=987654,status='approved',external_reference=order.reference,collector_id=42,
    transaction_amount=float(order.amount),currency_id='MXN',live_mode=False,transaction_amount_refunded=0)
old=wallet.balance
for invalid in (dict(payment,status='pending'),dict(payment,transaction_amount=1),dict(payment,currency_id='USD'),dict(payment,live_mode=True)):
    with patch.object(type(mp),'_request',return_value=invalid),patch.object(type(mp),'_configuration',return_value=config):orders._reconcile('987654')
    assert wallet.balance==old
with patch.object(type(mp),'_request',return_value=payment):
    orders._reconcile('987654');orders._reconcile('987654')
assert wallet.balance==old+order.units and order.state=='credited'
with patch.object(type(mp),'_request',return_value=dict(payment,status='refunded',transaction_amount_refunded=1)):
    orders._reconcile('987654')
assert wallet.blocked and order.state=='review'
wallet._write_internal({'blocked':False})
# A second application uses the same public-to-server contract without stamping logic.
tariff2=env['xas.app.credit.tariff'].create({'name':'QA Exportación','application':'QA Reportes','code':'qa.export','units':2})
quote2=uses._quote(env.cr.dbname,'test','qa.export','report:42','QA operator','QA company',quantity=2)
assert quote2['units']==4 and tariff2.usage_notes
old=wallet.balance
reserved2=uses._reserve_confirmed(env.cr.dbname,'test','qa.export','report:42',quote2['token'],'QA operator','QA company',note='Exportación solicitada por el usuario.')
assert reserved2.units==4 and reserved2.quantity==2 and wallet.balance==old-4
assert uses._reserve_confirmed(env.cr.dbname,'test','qa.export','report:42',quote2['token'])==reserved2
reserved2._consume('QA-export-result');reserved2._consume('QA-export-result')
assert wallet.balance==old-4 and 'Exportación' in reserved2.note
assert all(r.note for r in env['xas.app.credit.ledger'].search([('reference','=','report:42')]))
try: uses._reserve_confirmed(env.cr.dbname,'test','qa.export','report:43',quote2['token'])
except UserError: pass
else: raise AssertionError('Confirmation was reused for another action')
quote3=uses._quote(env.cr.dbname,'test','qa.export','report:44')
reserved3=uses._reserve_confirmed(env.cr.dbname,'test','qa.export','report:44',quote3['token'])
reserved3._release('QA: exportación rechazada antes de iniciar');reserved3._release('QA: idempotencia')
assert wallet.reserved==0
# Real broker path: package preferred, then credits. Mock PAC and child funding.
broker=env['xas.sw.broker'].with_context(xas_credit_actor='QA operator')
stock=env['xas.sw.stock']._locked('test')
stock._change(xas_purchased=stock.xas_purchased+100)
sw=broker._wallet(env.cr.dbname,'EKU9003173C9')
child=env['xas.sw.child.account']._create_internal({'xas_wallet_id':sw.id,'xas_name':'QA company',
    'xas_rfc':sw.xas_rfc,'xas_environment':'test','xas_email':'qa@example.invalid','xas_state':'ready','xas_user_id':'QA-CHILD'})
plain=b'<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Version="4.0" Fecha="2026-12-03T10:00:00" SubTotal="1" Moneda="MXN" Total="1" TipoDeComprobante="I" Exportacion="01" LugarExpedicion="64000" NoCertificado="00001000000000000000" Certificado="Y2VydA==" Sello="c2VsbG8="><cfdi:Emisor Rfc="EKU9003173C9" Nombre="QA" RegimenFiscal="601"/><cfdi:Receptor Rfc="AAA010101AAA" Nombre="QA" DomicilioFiscalReceptor="64000" RegimenFiscalReceptor="601" UsoCFDI="G03"/><cfdi:Conceptos><cfdi:Concepto ClaveProdServ="01010101" Cantidad="1" ClaveUnidad="H87" Descripcion="QA" ValorUnitario="1" Importe="1" ObjetoImp="01"/></cfdi:Conceptos></cfdi:Comprobante>'
def confirmed(key):
    quote=broker._stamp(env.cr.dbname,sw.xas_rfc,key,'QA',plain,True)
    if 'credit_confirmation' in quote:
        return broker._stamp(env.cr.dbname,sw.xas_rfc,key,'QA',plain,True,credit_token=quote['credit_confirmation']['token'])
    return quote
calls=[]
def stamp(*args,**kwargs):
    calls.append(kwargs)
    uuid=str(uuid4()).upper()
    xml=plain.replace(b'</cfdi:Comprobante>',('<cfdi:Complemento><tfd:TimbreFiscalDigital xmlns:tfd="http://www.sat.gob.mx/TimbreFiscalDigital" Version="1.1" FechaTimbrado="2026-12-03T10:00:01" RfcProvCertif="AAA010101AAA" NoCertificadoSAT="00001000000000000000" SelloSAT="c2VsbG8=" UUID="%s" SelloCFD="c2VsbG8="/></cfdi:Complemento></cfdi:Comprobante>'%uuid).encode())
    return SimpleNamespace(xml=xml,pdf=None,document_id=uuid)
wallet._write_internal({'stamp_fallback':False})
sw._move('QA:package','credit',1,'QA package')
env.cr.commit()
with patch.object(type(broker),'_child_account',return_value=child),patch.object(type(child),'_service',return_value=object()),patch.object(type(child),'_ensure_stamp_balance',return_value=None),patch.object(type(child),'_ensure_credit_stamp_balance',return_value=None),patch.object(pac_registry,'build_pac',return_value=SimpleNamespace(stamp=stamp)):
    old=wallet.balance
    result=broker._stamp(env.cr.dbname,sw.xas_rfc,'QA:package-first','QA',plain,True)
    assert result['package_confirmation']['quantity']==1 and sw.xas_balance==1 and wallet.balance==old and not calls
    result=broker._stamp(env.cr.dbname,sw.xas_rfc,'QA:package-first','QA',plain,True,package_confirmed=True)
    assert result.get('uuid') and wallet.balance==old and sw.xas_balance==0
    pending=broker._stamp(env.cr.dbname,sw.xas_rfc,'QA:optout','QA',plain,True)
    assert pending['credit_confirmation']['units']==1 and wallet.balance==old and len(calls)==1
    stolen=broker._stamp(env.cr.dbname,sw.xas_rfc,'QA:other','QA',plain,True,credit_token=pending['credit_confirmation']['token'])
    assert stolen.get('credit_confirmation') and wallet.balance==old

    wallet._write_internal({'stamp_fallback':True,'stamp_unit_limit':1});env.cr.commit()
    result=confirmed('QA:credit')
    assert result.get('uuid') and wallet.balance==old-1 and wallet.reserved==0
    assert confirmed('QA:credit')['uuid']==result['uuid']
    assert len(calls)==2
    with patch.object(pac_registry,'build_pac',return_value=SimpleNamespace(stamp=lambda *a,**k:(_ for _ in ()).throw(TimeoutError()))):
        uncertain=confirmed('QA:timeout')
    assert uncertain.get('error') and wallet.reserved==1
    job=env['xas.sw.stamp'].search([('xas_key','=','QA:timeout')],limit=1)
    job._release_rejected('QA explicit non-emission evidence: document rejected with no UUID. This fixture is synthetic.')
    assert wallet.reserved==0 and sw.xas_balance==0,'Credit release created free package timbre'
    tariff=env['xas.app.credit.tariff'].search([('code','=','cfdi.stamp')],limit=1)
    tariff.units=2
    old_quote=broker._stamp(env.cr.dbname,sw.xas_rfc,'QA:price-change','QA',plain,True)['credit_confirmation']
    tariff.units=3
    refreshed=broker._stamp(env.cr.dbname,sw.xas_rfc,'QA:price-change','QA',plain,True,credit_token=old_quote['token'])
    assert refreshed['credit_confirmation']['units']==3 and wallet.reserved==0

# Pre-PAC failure returns credits and cannot create a free package entitlement.
tariff.units=1
wallet._write_internal({'stamp_unit_limit':1});env.cr.commit()
old=wallet.balance
with patch.object(type(broker),'_child_account',return_value=child),patch.object(type(child),'_service',return_value=object()),patch.object(type(child),'_ensure_credit_stamp_balance',side_effect=TimeoutError()):
    try:confirmed('QA:funding-timeout')
    except UserError:pass
    else:raise AssertionError('Funding failure was accepted')
assert wallet.balance==old and wallet.reserved==0 and sw.xas_balance==0
funds=[]
def child_request(self,method,path,**kw):
    funds.append((method,path,kw))
    if method=='GET':return {'data':{'idUser':'QA-CHILD','isUnlimited':False,'stampsBalance':0}}
    assert kw['payload']['stamps']==1
    return {'data':1}
with patch.object(type(broker),'_child_account',return_value=child),patch.object(type(child),'_service',return_value=object()),patch.object(type(child),'_request',child_request),patch.object(pac_registry,'build_pac',return_value=SimpleNamespace(stamp=stamp)):
    result=confirmed('QA:funding-one')
assert result.get('uuid') and len(funds)==2 and wallet.balance==old-1 and not child.xas_funding_pending
# A new remote sync must include pending credit-backed fiscal operations.
with patch.object(type(broker),'_child_account',return_value=child),patch.object(type(child),'_service',return_value=object()),patch.object(type(child),'_ensure_credit_stamp_balance',return_value=None),patch.object(pac_registry,'build_pac',return_value=SimpleNamespace(stamp=lambda *a,**k:(_ for _ in ()).throw(TimeoutError()))):
    confirmed('QA:owed-credit')
assert sw._remote_owed()==sw.xas_balance+sw.xas_reserved+1
# Two independent requests cannot spend the same last credit.
from concurrent.futures import ThreadPoolExecutor
from psycopg2 import errors
production._move('QA:race-opening','credit',1)
env.cr.commit()
def concurrent_reserve(reference):
    for attempt in range(4):
        try:
            with Registry(env.cr.dbname).cursor() as cr:
                concurrent=api.Environment(cr,SUPERUSER_ID,{})
                concurrent['xas.app.credit.use']._reserve(env.cr.dbname,'production','cfdi.stamp',reference)
                cr.commit();return True
        except errors.SerializationFailure:continue
        except UserError:return False
    raise AssertionError('Serialization did not settle')
with ThreadPoolExecutor(max_workers=2) as pool:
    results=list(pool.map(concurrent_reserve,['QA:race-a','QA:race-b']))
assert sorted(results)==[False,True]
env.cr.rollback();production.invalidate_recordset()
assert production.balance==0 and production.reserved==1

# Every model view must compile; no browser or provider is involved.
for model,view in [('xas.app.credit.client','client_form'),('xas.app.credit.wallet','wallet_form'),('xas.app.credit.order','order_form')]:
    env[model].get_view(env.ref('xas_app_credits.'+view).id,'form')
bundle=env['ir.qweb']._get_asset_bundle('web.assets_backend');bundle.css();assert not bundle.css_errors;bundle.js()
env.cr.commit()
network.stop()
print('APP_CREDITS_QA_OK: ledger, no overdraft, permissions, snapshots, MP mismatches/duplicates/refunds, package priority, per-operation consent, scoped tokens, credit consumption, timeout/release, no free stamps, tariff consent, views/assets; no external calls')
