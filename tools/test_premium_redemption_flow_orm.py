from unittest.mock import patch
from lxml import etree
from odoo.exceptions import UserError
assert env.cr.dbname=='xas_premium_flow_qa'
model=env['xas.tuerp.premium.access']
with patch.object(type(model),'default_get',lambda self,names:{}):
    wizard=model.create({'code':'DIC02GIO','reviewed_code':'DIC02GIO','terms':'old-terms','summary':'<p>Previous plan</p>','replacement_warning':'<p>Previous warning</p>','accept_conditions':True,'accept_replacement':True})
action=wizard.action_back_to_code()
assert action['res_id']==wizard.id and action['target']=='new' and action['views']
assert wizard.code=='DIC02GIO'
assert not any([wizard.terms,wizard.reviewed_code,wizard.summary,wizard.replacement_warning,wizard.accept_conditions,wizard.accept_replacement])
try:
    wizard.action_redeem()
except UserError as e:
    assert 'Consulta primero' in str(e)
else:
    raise AssertionError('Previous quote remained redeemable')
arch=etree.fromstring(model.get_view(env.ref('xas_tu_erp_base.view_premium_access').id,'form')['arch'])
for cls in ('xas_premium_coupon_entry','xas_premium_coupon_intro','xas_premium_coupon_hint','xas_premium_note'):
    assert arch.xpath('//*[@class=$cls]',cls=cls)[0].get('invisible')=='terms'
assert arch.xpath('//button[@name="action_back_to_code"]')[0].get('invisible')=='not terms'
assert arch.xpath('//button[@name="action_redeem"]')[0].get('invisible')=='not terms'
env.cr.rollback()
print('PREMIUM_FLOW_QA_OK: lookup hidden after review, native return action, input preserved, terms/consents cleared, stale activation rejected')
from types import SimpleNamespace
from datetime import date
fake=SimpleNamespace(plan_id=SimpleNamespace(name='<Premium & Plus>'),duration_days=90,penalty_days=2,valid_until=date(2026,12,31))
body=model._promotion_summary(fake)
assert '&lt;Premium &amp; Plus&gt;' in body and '90' in body and '2 días adicionales' in body and 'xas_premium_offer_duration' in body
fake.penalty_days=0
assert 'no tiene penalización' in model._promotion_summary(fake)
print('PREMIUM_OFFER_QA_OK: escaped plan, duration, deadline, penalty and no-penalty variants')
