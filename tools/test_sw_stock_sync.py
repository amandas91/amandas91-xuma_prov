"""Run in a disposable admin clone with outbound calls forbidden."""
from types import SimpleNamespace
from unittest.mock import patch
from odoo.exceptions import UserError

assert env.cr.dbname.startswith('CODEX_TEST_SW_SYNC')
env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.central_db',env.cr.dbname)
env.cr.execute('UPDATE ir_cron SET active=false')
stock=env['xas.sw.stock']._locked('test')
wallets=env['xas.sw.wallet'].search([('xas_environment','=','test')])
children=env['xas.sw.child.account'].search([('xas_wallet_id','in',wallets.ids)])
# Pending transfers must remain conservative, then test fully delivered balances.
for c in children:
 c._write_internal({'xas_funding_pending':False})
for o in env['xas.sw.order'].search([('xas_wallet_id','in',wallets.ids),('xas_sw_delivery_state','in',['sending','uncertain'])]):
 o._write_internal({'xas_sw_delivery_state':'done'})
original=[(w.id,w.xas_balance,w.xas_reserved,w.xas_consumed) for w in wallets]
parent_balance=11066
fund_children=True
calls=[]
def remote(record, method, path, **kwargs):
 assert method=='GET', (method,path)
 calls.append(path)
 if path.endswith('/users/balance'):
  return {'data':{'stampsBalance':parent_balance,'stampsUsed':0,'stampsAssigned':58,'isUnlimited':False},'status':'success'}
 child=children.filtered(lambda c:path.endswith(c.xas_user_id))
 assert len(child)==1,path
 return {'data':{'idUser':child.xas_user_id,'stampsBalance':child.xas_wallet_id.xas_balance+child.xas_wallet_id.xas_reserved if fund_children else 0,'isUnlimited':False},'status':'success'}
with patch('requests.sessions.Session.request',side_effect=AssertionError('External call forbidden')), patch.object(type(children),'_request',remote):
 stock._sync_remote()
 expected=sum(w.xas_balance+w.xas_reserved for w in wallets if not children.filtered(lambda c:c.xas_wallet_id==w and c.xas_state=='ready'))
 assert stock.xas_remote_sellable==11066-expected
 purchased=stock.xas_purchased
 assert stock._free_to_sell()>=10
 assert stock.xas_purchased==purchased  # Reading SW never fabricates a purchase.
 parent_balance=0
 assert stock._free_to_sell()==0
 assert stock.xas_available>=sum(wallets.mapped('xas_balance'))  # Delivered balances still fund stamps.
 parent_balance=11066;fund_children=False
 assert stock._free_to_sell()==max(0,parent_balance-sum(w.xas_balance+w.xas_reserved for w in wallets))
 fund_children=True
 stock._sync_remote()
 before=stock.xas_available
 r=env['xas.sw.receipt'].create({'name':'SYNC-MOCK-RECEIPT','xas_environment':'test','xas_quantity':1000})
 r.action_post()
 assert stock.xas_available==before  # A manual receipt cannot duplicate the synchronized capacity.
 assert [(w.id,w.xas_balance,w.xas_reserved,w.xas_consumed) for w in wallets]==original
 before=(stock.xas_remote_balance,stock.xas_remote_at)
 with patch.object(type(children),'_request',side_effect=UserError('Offline')):
  try:stock._free_to_sell();raise AssertionError('Stale capacity accepted')
  except UserError:pass
 assert (stock.xas_remote_balance,stock.xas_remote_at)==before
 # Checkout checks SW immediately; mock Mercado Pago, never make a payment.
 parent_balance=11066
 orders=env['xas.sw.order'];plan=env['xas.sw.plan'].search([('xas_quantity','=',10)],limit=1)
 assert plan
 with patch.object(type(orders),'_configuration',return_value=('TEST-FAKE','https://example.invalid','42',True)), patch.object(type(orders),'_request',return_value={'id':'FAKE','sandbox_init_point':'https://sandbox.mercadopago.com.mx/test'}):
  assert orders._new_checkout(wallets[0],plan)['target']=='new'
  parent_balance=0
  try:orders._new_checkout(wallets[0],plan);raise AssertionError('Sold with empty remote stock')
  except UserError as e:assert 'Contacta a ventas' in str(e) and 'No se inició ningún cobro' in str(e)
print('SW_SYNC_PARENT_AUTHORITY_NO_DOUBLE_COUNT_NO_STALE_CHECKOUT_NO_EXTERNAL_CALLS_OK')
env.cr.rollback()
