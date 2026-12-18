from unittest.mock import patch
from types import SimpleNamespace
import importlib
from odoo.exceptions import UserError
assert env.cr.dbname.startswith('CODEX_TEST_SW_RETRY')
env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.central_db',env.cr.dbname)
env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.environment','test')
env.cr.execute('UPDATE ir_cron SET active=false')
m=importlib.import_module('odoo.addons.xas_sw_cfdi.models.broker')
b=env['xas.sw.broker'];s=env['xas.sw.stamp'].browse(9);w=s.xas_wallet_id
assert s.xas_state=='uncertain'
balance=w.xas_balance
with patch.object(m,'xml_identity',return_value=(w.xas_rfc,'seal',s.xas_digest)):
    result=b._stamp_locked(w.xas_database,w.xas_rfc,s.xas_key,'test',b'xml',True)
    assert 'reserva ya está liberada' in result['error'] and s.xas_state=='released'
assert w.xas_balance==balance+1
# Una respuesta incierta nunca se libera, aunque cambie el documento.
u=env['xas.sw.stamp']._create_internal({'xas_key':'test:uncertain','xas_wallet_id':w.id,'xas_digest':'old','xas_seal':'seal','xas_state':'uncertain','xas_error':'Timeout'})
with patch.object(m,'xml_identity',return_value=(w.xas_rfc,'seal','changed')):
    result=b._stamp_locked(w.xas_database,w.xas_rfc,u.xas_key,'test',b'xml',True)
assert 'resultado confirmado' in result['error'] and u.xas_state=='uncertain'
# Un timbrado existente devuelve su resultado sin volver a llamar al PAC.
d=env['xas.sw.stamp'].search([('xas_state','=','done'),('xas_wallet_id','=',w.id)],limit=1)
with patch.object(m,'xml_identity',return_value=(w.xas_rfc,'seal',d.xas_digest)):
    result=b._stamp_locked(w.xas_database,w.xas_rfc,d.xas_key,'test',b'xml',True)
assert result['uuid']==d.xas_uuid
with patch.object(m,'xml_identity',return_value=(w.xas_rfc,'seal','different')):
    result=b._stamp_locked(w.xas_database,w.xas_rfc,d.xas_key,'test',b'xml',True)
assert d.xas_uuid in result['error']
print('AUTO_RELEASE_UNCHANGED_NO_RESEND_UNCERTAIN_BLOCKED_DONE_RECOVERED_OK')
env.cr.rollback()
