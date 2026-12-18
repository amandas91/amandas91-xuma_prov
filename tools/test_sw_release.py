"""Regresión transaccional de liberación; ejecutar sólo en copia desechable."""
from odoo.exceptions import UserError, AccessError
assert env.cr.dbname.startswith('CODEX_TEST_SW_RELEASE')
env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.central_db', env.cr.dbname)
env.cr.execute('UPDATE ir_cron SET active=false')
s=env['xas.sw.stamp'].browse(6)
assert s.xas_state=='uncertain' and not s.xas_uuid
w=s.xas_wallet_id
stock=env['xas.sw.stock']._locked(w.xas_environment)
before=(w.xas_balance,w.xas_reserved,w.xas_consumed,stock.xas_reserved,stock.xas_consumed)
key=s.xas_key
try:s._release_rejected('')
except UserError:pass
else:raise AssertionError('Falta evidencia')
wizard=env['xas.sw.reconcile.wizard'].create({'xas_stamp_id':s.id,'xas_resolution':'release','xas_evidence':'Rechazo explícito verificado en pruebas'})
try:wizard.action_recover()
except UserError:pass
else:raise AssertionError('Falta confirmación humana')
wizard.xas_no_stamp_confirmed=True
wizard.action_recover()
assert (w.xas_balance,w.xas_reserved,w.xas_consumed,stock.xas_reserved,stock.xas_consumed)==(before[0]+1,before[1]-1,before[2],before[3]-1,before[4])
assert s.xas_state=='released' and s.xas_original_key==key and s.xas_released_by==env.user
assert not env['xas.sw.stamp'].search_count([('xas_wallet_id','=',w.id),('xas_key','=',key)])
s._release_rejected('Segundo intento no debe devolver otro timbre')
assert w.xas_balance==before[0]+1
assert env['xas.sw.ledger'].search_count([('xas_key','=','release:6')])==1
try:s._recover_uuid('11111111-1111-1111-1111-111111111111')
except UserError:pass
else:raise AssertionError('No consumir reserva liberada')
done=env['xas.sw.stamp'].search([('xas_state','=','done')],limit=1)
assert done
try:done._release_rejected('Rechazo falso de documento timbrado')
except UserError:pass
else:raise AssertionError('No liberar timbrados')
print('RELEASE_EVIDENCE_HUMAN_CONFIRMATION_IDEMPOTENT_HISTORY_RETRY_DONE_GUARD_OK')
env.cr.rollback()
