from datetime import timedelta
from odoo import fields
assert env.cr.dbname=='xas_premium_share_qa'
code=env['xas.tuerp.premium.code'].create({'code':'QA_SHARE_2026','plan_id':env['xas.tuerp.subscription.plan'].search([('active','=',True)],limit=1).id,'valid_until':fields.Date.today()+timedelta(days=30),'duration_days':90,'penalty_days':2})
code.action_confirm()
mail_count=env['mail.mail'].search_count([])
action=code.action_send_premium_email()
assert action['res_model']=='mail.compose.message' and action['views']
template=env.ref('xas_tu_erp_administrator.mail_template_premium_invitation')
body=template._render_field('body_html',code.ids)[code.id]
assert code.code in body and '90' in body and '2' in body and 'no se suman' in body
composer=env['mail.compose.message'].with_context(**action['context']).create({})
assert composer.template_id==template and code.code in composer.body
assert not composer.partner_ids,'Recipients must be explicitly chosen'
assert env['mail.mail'].search_count([])==mail_count,'Opening composer sent mail'
view=code.get_view(env.ref('xas_tu_erp_administrator.view_premium_code_form').id,'form')
assert 'xas_premium_code_copy' in view['arch'] and 'action_send_premium_email' in view['arch']
bundle=env['ir.qweb']._get_asset_bundle('web.assets_backend');bundle.css();assert not bundle.css_errors;bundle.js()
env.cr.rollback()
print('PREMIUM SHARE QA: rendered terms and code, native composer template, empty recipients, no mail sent, native editable copy widget and assets OK')
