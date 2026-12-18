from datetime import timedelta
from pathlib import Path
from odoo import fields
assert env.cr.dbname=='xas_premium_email_qa'
instance=env['xas.tuerp.customer.instance'].search([('state','=','active'),('xas_access_url','!=',False)],limit=1)
plan=env['xas.tuerp.subscription.plan'].search([('active','=',True),('xas_level','>',0)],order='xas_level asc',limit=1)
code=env['xas.tuerp.premium.code'].create({'code':'QA_EMAIL_DESIGN','plan_id':plan.id,'valid_until':fields.Date.today()+timedelta(days=30)})
use=env['xas.tuerp.premium.use'].create({'code_id':code.id,'instance_id':instance.id,'plan_id':plan.id,'activated_on':fields.Date.today(),'expires_on':fields.Date.today()+timedelta(days=89),'last_checked_on':fields.Date.today(),'penalty_days':2,'duration_days':90})
body=use._notification_body('¡Tu código premium está activo!','Legacy activation text',activation=True)
assert plan.name in body and '90' in body and 'Su acceso premium está activo' in body
assert 'INGRESAR' in body and instance.xas_access_url in body
assert 'Legacy activation text' not in body and 'penaliza' not in body.lower()
assert 'USO DIARIO' not in body
count=env['mail.mail'].search_count([])
use._notify('Activación QA','Legacy activation text',activation=True)
mail=env['mail.mail'].search([],order='id desc',limit=1)
assert env['mail.mail'].search_count([])==count+1 and mail.state=='outgoing'
assert mail.email_to==instance.xas_email and 'SU PLAN' in mail.body_html
Path('/tmp/premium-activation-preview.html').write_text('<!doctype html><html lang="es"><meta charset="UTF-8"><body style="margin:0">'+str(body)+'</body></html>')
use.penalty_days=0
assert 'penaliza' not in use._notification_body('Activación','',activation=True).lower()
change=use._notification_body('Ajuste por inactividad','Se descontaron 2 días por inactividad.')
assert 'Se descontaron 2 días' in change and 'Actualización de su acceso premium' in change
env.cr.rollback()
print('PREMIUM_EMAIL_QA_OK: activation, dates, CTA, terms, zero penalty and inactivity variants; mail queued only in rolled-back QA transaction, no email sent')
