from datetime import timedelta
from odoo import fields
from odoo.exceptions import ValidationError
assert env.cr.dbname=='xas_premium_messages_qa'
instance=env['xas.tuerp.customer.instance'].search([('state','=','active'),('xas_plan_id.xas_level','>',0),('xas_subscription_end','>=',fields.Date.today())],limit=1)
assert instance
code=env['xas.tuerp.premium.code'].create({'code':'QA_MESSAGES','plan_id':instance.xas_plan_id.id,'valid_until':fields.Date.today()+timedelta(days=15)})
code.action_confirm()
def message():
    try: code._redemption_preview(instance.xas_database_name)
    except ValidationError as e: return str(e)
    raise AssertionError('Expected rejection')
first=message()
assert 'superior al' in first and 'no son acumulables' in first
assert instance.xas_plan_id.name not in first and 'nivel' not in first
env['xas.tuerp.premium.use'].create({'code_id':code.id,'instance_id':instance.id,'plan_id':code.plan_id.id,'activated_on':fields.Date.today(),'expires_on':fields.Date.today()+timedelta(days=10),'last_checked_on':fields.Date.today(),'state':'superseded'})
second=message()
assert second == 'Este código ya fue utilizado anteriormente. Por favor, intente con un código diferente.'
assert 'superior al' not in second and 'nivel' not in second
code.action_cancel()
assert message()==second,'History must remain clear after cancellation'
env.cr.rollback()
print('PREMIUM_MESSAGES_QA_OK: friendly same/lower plan rejection, no names or levels, historical redemption takes priority even after cancellation')
