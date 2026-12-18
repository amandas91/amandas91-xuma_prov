from datetime import timedelta
from unittest.mock import patch
from odoo.exceptions import ValidationError, AccessError
from odoo.addons.xas_tu_erp_administrator.models import premium_code as mod

assert env.cr.dbname == 'xas_premium_qa_admin', 'Run only against the isolated QA database'
codes=env['xas.tuerp.premium.code']
uses=env['xas.tuerp.premium.use']
instances=env['xas.tuerp.customer.instance']
instance=instances.search([('xas_database_name','=','don-gio')],limit=1)
assert instance
instance.with_context(premium_internal=True).write({'xas_database_name':'xas_premium_qa_orm','xas_email':'premium-orm@example.invalid'})
# All identities now point to a dedicated QA database and a reserved invalid mailbox.
instance.with_context(premium_internal=True).write({'xas_auto_renew':False,'xas_subscription_end':False,'xas_subscription_state':'trial','xas_plan_id':env.ref('xas_tu_erp_administrator.subscription_plan_trial').id})
plan=env['xas.tuerp.subscription.plan'].search([('active','=',True)], order='xas_level desc',limit=1)
day=mod.today()
code=codes.create({'code':' promo2dicqa ','plan_id':plan.id,'valid_until':day+timedelta(days=20),'duration_days':90,'penalty_days':2,'max_uses':1})
code.action_confirm()
assert code.code=='PROMO2DICQA'
result=codes._redeem(instance.xas_database_name,code.code,code._redemption_preview(instance.xas_database_name)[1]['terms'])
assert result['remaining']==90
use=uses.search([('code_id','=',code.id)])
assert use.last_checked_on==day and use.expires_on==day+timedelta(days=89)
assert code.use_count==1 and code.remaining_uses==0
other=instances.search([('id','!=',instance.id),('state','=','active')],limit=1)
assert other
other.with_context(premium_internal=True).write({'xas_database_name':'xas_premium_qa_other','xas_email':'other-qa@example.invalid','xas_auto_renew':False,'xas_subscription_end':False,'xas_subscription_state':'trial','xas_plan_id':env.ref('xas_tu_erp_administrator.subscription_plan_trial').id})
try:
 with env.cr.savepoint():codes._redeem(other.xas_database_name,code.code,code._redemption_preview(other.xas_database_name)[1]['terms'])
except ValidationError as error:assert 'máximo' in str(error)
else:raise AssertionError('Maximum bases was not enforced')
mail=env['mail.mail'].search([('email_to','=',instance.xas_email),('subject','=','¡Tu código premium está activo!')],limit=1)
assert mail and str(use.expires_on) in mail.body_html
for operation in (lambda:codes._redeem(instance.xas_database_name,code.code,'stale-terms'),lambda:code.write({'duration_days':30}),lambda:code.unlink()):
 try:
  with env.cr.savepoint(): operation()
 except ValidationError: pass
 else: raise AssertionError('Expected validation')
# Evidence reader mocked, tests no access to customer data.
class FakeHistory:
 def search_count(self,*args,**kwargs):return self.count
 count=0
history=FakeHistory()
class FakeEnv:
 def __getitem__(self,name):return history
class FakeCursor:
 def __enter__(self):return self
 def __exit__(self,*args):pass
class FakeRegistry:
 def cursor(self):return FakeCursor()
with patch.object(mod,'Registry',return_value=FakeRegistry()), patch.object(mod.api,'Environment',return_value=FakeEnv()), patch.object(mod,'today',return_value=day+timedelta(days=2)):
 use._check_until(day+timedelta(days=1))
 assert use.expires_on==day+timedelta(days=87)
 assert len(use.check_ids)==1 and use.check_ids.deducted_days==2
 use._check_until(day+timedelta(days=1))
 assert len(use.check_ids)==1,'Duplicate daily penalty'
 history.count=1
 use._check_until(day+timedelta(days=2))
 assert len(use.check_ids)==2 and use.expires_on==day+timedelta(days=87)
# Failed activity queries do not create a penalty or move checkpoint.
checkpoint=use.last_checked_on
with patch.object(mod,'Registry',side_effect=RuntimeError('offline')):
 try:
  with env.cr.savepoint():use._check_until(day+timedelta(days=3))
 except RuntimeError:pass
assert use.last_checked_on==checkpoint
# Replacing the subscription stops any further deductions.
instance.write({'xas_subscription_end':day+timedelta(days=365)})
assert use.state=='superseded'
# Initial plan accepts upgrades even when the default auto-renew flag is set.
trial=env.ref('xas_tu_erp_administrator.subscription_plan_trial')
silver=env.ref('xas_tu_erp_administrator.subscription_plan_silver')
gold=env.ref('xas_tu_erp_administrator.subscription_plan_gold')
other.with_context(premium_internal=True).write({'xas_plan_id':trial.id,'xas_subscription_end':day+timedelta(days=14),'xas_auto_renew':True,'xas_mp_preapproval_id':False})
upgrade=codes.create({'code':'UPGRADEQA','plan_id':silver.id,'valid_until':day+timedelta(days=20),'max_uses':2})
upgrade.action_confirm()
preview=upgrade._redemption_preview(other.xas_database_name)[1]
assert preview['remaining']==0
codes._redeem(other.xas_database_name,upgrade.code,preview['terms'])
assert other.xas_plan_id==silver
# Same/lower tiers cannot replace an active subscription.
for target in (trial,silver):
 invalid=codes.create({'plan_id':target.id,'valid_until':day+timedelta(days=20)})
 invalid.action_confirm()
 try:
  with env.cr.savepoint():invalid._redemption_preview(other.xas_database_name)
 except ValidationError as error:assert 'superior' in str(error)
 else:raise AssertionError('Same/lower tier allowed')
# Paid time is replaced only after explicit acknowledgement, never accumulated.
other.write({'xas_subscription_end':day+timedelta(days=19),'xas_subscription_state':'active'})
paid_upgrade=codes.create({'code':'PAIDUPGRADEQA','plan_id':gold.id,'valid_until':day+timedelta(days=20),'duration_days':90})
paid_upgrade.action_confirm()
preview=paid_upgrade._redemption_preview(other.xas_database_name)[1]
assert preview['remaining']==20
try:
 with env.cr.savepoint():codes._redeem(other.xas_database_name,paid_upgrade.code,preview['terms'])
except ValidationError as error:assert 'Confirma' in str(error)
else:raise AssertionError('Replacement did not require acknowledgement')
# A changed end date invalidates the previously reviewed terms.
other.write({'xas_subscription_end':day+timedelta(days=18)})
try:
 with env.cr.savepoint():codes._redeem(other.xas_database_name,paid_upgrade.code,preview['terms'],True)
except ValidationError as error:assert 'cambiaron' in str(error)
else:raise AssertionError('Stale plan allowed')
preview=paid_upgrade._redemption_preview(other.xas_database_name)[1]
codes._redeem(other.xas_database_name,paid_upgrade.code,preview['terms'],True)
assert other.xas_subscription_end==day+timedelta(days=89)
assert uses.search([('code_id','=',upgrade.id)]).state=='superseded'
print('PREMIUM UPGRADE: initial flag, tier ordering, replacement acknowledgement, stale review, no accumulation OK')
# No catalogue access for an internal customer user.
user=env['res.users'].search([('active','=',True),('share','=',False),('id','not in',[1,2])],limit=1)
if user and not user.has_group('base.group_system'):
 try:codes.with_user(user).search_count([])
 except AccessError:pass
 else:raise AssertionError('Catalogue leaked')
env.cr.rollback()
print('PREMIUM ORM: activation, 90-day expiry, single-use, cap, email queue, immutable history, no-activity penalty, activity exemption, idempotency, outage safety, paid replacement OK')
