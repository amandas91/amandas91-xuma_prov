from unittest.mock import patch
from odoo.exceptions import UserError
assert env.cr.dbname.startswith('CODEX_TEST_SW_SYNC')
params=env['ir.config_parameter'].sudo()
params.set_param('xas_sw_cfdi.central_db',env.cr.dbname)
stock=env['xas.sw.stock']._locked('test')
with patch('requests.sessions.Session.request',side_effect=AssertionError('Network forbidden')):
 for threshold,balance,expected in [(0,0,'disabled'),(100,101,'ok'),(100,100,'low'),(100,0,'low')]:
  params.set_param('xas_sw_cfdi.test.reorder_point',str(threshold))
  stock._change(xas_remote_sellable=balance)
  stock.invalidate_recordset(['xas_reorder_point', 'xas_reorder_status'])
  assert stock.xas_reorder_status==expected,(threshold,balance,stock.xas_reorder_status)
print('REORDER_DISABLED_ABOVE_EQUAL_BELOW_OK')
env.cr.rollback()
