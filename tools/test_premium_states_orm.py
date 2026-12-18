"""Run only on a disposable ADMIN_TU_ERP copy; never send mail or grant access."""
from datetime import timedelta
from odoo import fields
from odoo.exceptions import ValidationError
assert env.cr.dbname == 'xas_premium_states_qa'
model = env['xas.tuerp.premium.code']
# The migration must retain existing active campaigns, not reset them to draft.
assert not model.with_context(active_test=False).search_count([('state', '=', 'draft')])
plan = env['xas.tuerp.subscription.plan'].search([('active', '=', True)], limit=1)
vals = {'code': 'QA_STATES', 'plan_id': plan.id, 'valid_until': fields.Date.today() + timedelta(days=30)}

def blocked(fn):
    try:
        with env.cr.savepoint():
            fn()
    except ValidationError:
        return
    raise AssertionError('Operation should have been blocked')

code = model.with_context(default_state='confirmed').create(vals)
assert code.state == 'draft'
code.write({'duration_days': 40, 'max_uses': 5})
blocked(lambda: code._redemption_preview('irrelevant'))
blocked(code.action_send_premium_email)
blocked(lambda: model.create(dict(vals, code='QA_BYPASS', state='confirmed')))
code.action_confirm()
assert code.state == 'confirmed'
for field, value in {'code':'CHANGED','plan_id':plan.id,'active':False,'valid_from':code.valid_from,'valid_until':code.valid_until,'duration_days':99,'penalty_days':0,'max_uses':10}.items():
    blocked(lambda: code.write({field:value}))
blocked(lambda: code.write({'state':'draft'}))
blocked(code.unlink)
assert code.action_send_premium_email()['res_model'] == 'mail.compose.message'
# Flush tracking and check that the current author and old/new state are retained.
env.flush_all()
tracking = env['mail.tracking.value'].search([('mail_message_id.model','=',model._name),('mail_message_id.res_id','=',code.id),('field_id.name','=','state')])
assert any(t.old_value_char == 'Borrador' and t.new_value_char == 'Confirmado' for t in tracking), tracking
assert all(t.mail_message_id.author_id == env.user.partner_id for t in tracking)
code.action_cancel()
assert code.state == 'cancelled'
blocked(lambda: code._redemption_preview('irrelevant'))
blocked(code.action_send_premium_email)
blocked(lambda: code.write({'max_uses':20}))
blocked(lambda: code.write({'state':'confirmed'}))
blocked(lambda: code.write({'state':'draft', 'duration_days': 22}))
# Batches cannot unlock a confirmed record through another draft.
draft = model.create(dict(vals, code='QA_BATCH'))
blocked(lambda: (draft | code).write({'duration_days':55}))
draft.action_cancel()
blocked(lambda: draft.write({'penalty_days':0}))
view = code.get_view(env.ref('xas_tu_erp_administrator.view_premium_code_form').id,'form')
assert 'statusbar' in view['arch'] and 'xas_code_cards' in view['arch']
bundle = env['ir.qweb']._get_asset_bundle('web.assets_backend')
bundle.css(); assert not bundle.css_errors
bundle.js()
env.cr.rollback()
print('PREMIUM_STATES_QA_OK: migration, transitions, all locked terms, batch/API bypasses, tracking author and values, preview/email guards, compiled view/assets')
