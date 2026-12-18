from datetime import date
from unittest.mock import patch
from odoo.addons.xas_tu_erp_administrator.models import mercado_pago_transaction as mod
assert env.cr.dbname=='xas_subscription_qa'
instance=env['xas.tuerp.customer.instance'].search([('xas_database_name','=','don-gio')],limit=1)
instance.with_context(premium_internal=True).write({'xas_database_name':'xas_subscription_fake','xas_email':'subscription@example.invalid'})
tx=env['xas.tuerp.mercado.pago.transaction'].search([('xas_instance_id','=',instance.id),('xas_status','=','approved')],limit=1)
assert tx
currency=tx.xas_currency_id.name
invoices=[{'id':str(n),'preapproval_id':tx.xas_preapproval_id,'external_reference':tx.xas_external_reference,'currency_id':currency,'transaction_amount':tx.xas_amount,'date_created':f'2026-{m:02d}-15T20:00:00Z','payment':{'status':'approved'}} for n,m in [(101,9),(102,10),(103,11),(104,12)]]
tx.write({'xas_authorized_payment_id':'103','xas_last_applied_installment_at':False,'xas_applied_installment_ids':[]})
cls=type(tx)
with patch.object(cls,'_api_request',return_value=invoices[2]),patch.object(cls,'process_preapproval',return_value='authorized'),patch.object(cls,'_grant_benefit',autospec=True) as grant:
 for _ in range(2):
  for invoice in invoices[:3]:tx._process_authorized_payment_data(invoice)
 assert grant.call_count==0 and tx.xas_authorized_payment_id=='103'
 tx._process_authorized_payment_data(invoices[3]);tx._process_authorized_payment_data(invoices[3]);tx._process_authorized_payment_data(invoices[0])
 assert grant.call_count==1 and tx.xas_authorized_payment_id=='104'
 assert tx.xas_last_applied_installment_at.date()==date(2026,12,15)
class Params:
 def sudo(self):return self
 def set_param(self,*a):pass
class FakeEnv:
 def __getitem__(self,key):return Params()
class Cursor:
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def commit(self):pass
class Reg:
 def cursor(self):return Cursor()
instance.xas_mp_preapproval_id=tx.xas_preapproval_id
with patch.object(mod,'Registry',return_value=Reg()),patch.object(mod.api,'Environment',return_value=FakeEnv()):
 tx._grant_benefit()
assert instance.xas_subscription_start==date(2026,12,15) and instance.xas_subscription_end==date(2027,1,15)
env.flush_all();env.cr.precommit.run()
instance.with_user(env.ref('base.user_admin')).write({'xas_subscription_start':date(2026,12,16),'xas_subscription_end':date(2027,1,16),'xas_trial_end':date(2026,12,17)})
env.flush_all();env.cr.precommit.run()
messages=instance.message_ids.filtered(lambda m:m.author_id==env.ref('base.user_admin').partner_id)
tracked=messages.mapped('tracking_value_ids')
assert len(tracked.filtered(lambda t:t.field_id.name in ['xas_subscription_start','xas_subscription_end','xas_trial_end']))>=3
assert tracked.filtered(lambda t:t.old_value_datetime and t.new_value_datetime)
env.cr.rollback()
print('SUBSCRIPTION QA: repeated and out-of-order history skipped, legacy baseline, new quota applied once, provider period dates, manual date chatter author and before/after OK')
