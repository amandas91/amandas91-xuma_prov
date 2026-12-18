from unittest.mock import patch
from datetime import date
assert env.cr.dbname=='xas_plan_calendar_qa'
instance=env['xas.tuerp.customer.instance'].search([('xas_database_name','=','don-gio')],limit=1)
instance.with_context(premium_internal=True).write({'xas_database_name':'xas_calendar_fake','xas_email':'calendar@example.invalid'})
tx=env['xas.tuerp.mercado.pago.transaction'].search([('xas_instance_id','=',instance.id),('xas_status','=','approved')],limit=1)
assert tx
before=(instance.xas_plan_id,instance.xas_subscription_start,instance.xas_subscription_end,instance.xas_auto_renew)
records=[{'id':str(n),'preapproval_id':tx.xas_preapproval_id,'external_reference':tx.xas_external_reference,'currency_id':tx.xas_currency_id.name,'transaction_amount':tx.xas_amount,'date_created':f'2026-{month:02d}-15T20:00:00Z','payment':{'status':'approved'}} for n,month in [(901,9),(902,10),(903,11)]]
with patch.object(type(tx),'_api_request',return_value={'results':records,'paging':{'total':3}}):
 tx._backfill_paid_periods();tx._backfill_paid_periods()
periods=env['xas.tuerp.plan.period'].search([('transaction_id','=',tx.id)])
assert len(periods)==3 and instance.plan_period_count==3
assert before==(instance.xas_plan_id,instance.xas_subscription_start,instance.xas_subscription_end,instance.xas_auto_renew)
assert periods.filtered(lambda p:p.date_start==date(2026,11,15)).date_end==date(2026,12,15)
assert all(p.plan_color==tx.xas_plan_id.xas_card_color for p in periods)
old=[(p.id,p.date_start,p.date_end) for p in periods]
instance.with_context(premium_internal=True).write({'xas_subscription_start':date(2026,1,1),'xas_subscription_end':date(2026,1,31)})
assert old==[(p.id,p.date_start,p.date_end) for p in periods]
assert periods[0].days==31 and 'días' in periods[0].name
rejected=dict(records[0],id='904',payment={'status':'rejected'})
assert not tx._record_paid_period(rejected)
action=instance.action_view_plan_periods()
assert action['views'] and action['domain']==[('instance_id','=',instance.id)]
view=env['xas.tuerp.plan.period'].get_view(env.ref('xas_tu_erp_administrator.view_plan_period_calendar').id,'calendar')
assert 'plan_color' in view['arch']
instance.get_view(env.ref('xas_tu_erp_administrator.view_xas_tuerp_customer_instance_form').id,'form')
env.cr.rollback()
print('PLAN CALENDAR QA: provider backfill, no duplicate periods, no subscription changes, inclusive days, configured colors, manual edits preserve history, rejected payments excluded, views and button action OK')
