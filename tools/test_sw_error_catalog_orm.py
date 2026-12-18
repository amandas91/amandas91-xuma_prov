"""Run only on a disposable clone; no requests to SW or Mercado Pago."""
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch
from odoo.addons.xas_sw_cfdi.models import broker as module
from odoo.addons.xas_sw_cfdi.models.common import safe_pac_error

assert env.cr.dbname.startswith('CODEX_TEST_SW_CATALOG')
env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.central_db', env.cr.dbname)
env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.environment', 'test')
env.cr.execute('UPDATE ir_cron SET active=false')
broker = env['xas.sw.broker']
wallet = broker._wallet(env.cr.dbname, 'EKU9003173C9')
test_key = 'catalog:' + uuid4().hex
receipt = env['xas.sw.receipt'].create({'name': test_key, 'xas_environment': 'test', 'xas_quantity': 5})
receipt.action_post()
wallet._move(test_key + ':credit', 'credit', 5, 'MOCK', 'Demo')
env.cr.commit()
stock = env['xas.sw.stock']._locked('test')
before = (wallet.xas_balance, wallet.xas_reserved, wallet.xas_consumed)
child = SimpleNamespace(id=False, _service=lambda: None, _ensure_stamp_balance=lambda: None)
error = Exception()
error.response = SimpleNamespace(status_code=400, json=lambda: {
    'status': 'error', 'message': 'CFDI40179 - Tasa inválida',
    'messageDetail': 'TasaOCuota: 0.150000 no corresponde al impuesto.', 'data': None})
with patch('requests.sessions.Session.request', side_effect=AssertionError('Network forbidden')), \
        patch.object(type(broker), '_child_account', return_value=child), \
        patch.object(module, 'xml_identity', return_value=('EKU9003173C9', 'seal', 'digest')), \
        patch.object(module.CFDI, 'from_string', return_value=SimpleNamespace()), \
        patch.object(module.pac_registry, 'build_pac', return_value=SimpleNamespace(stamp=lambda *a, **k: (_ for _ in ()).throw(error))):
    first = broker._stamp_locked(env.cr.dbname, wallet.xas_rfc, test_key + ':rejected', 'Demo', b'fake', True)
    assert 'Cómo corregirlo' in first['error'] and '0.150000' in first['error']
    job = env['xas.sw.stamp'].search([('xas_original_key', '=', test_key + ':rejected')], limit=1)
    assert job.xas_state == 'released' and 'Cómo corregirlo' in job.xas_error
    # The archived key prevents reuse; test the historical/explicit retry branch separately.
    uncertain = env['xas.sw.stamp']._create_internal({'xas_wallet_id': wallet.id, 'xas_key': test_key + ':unknown',
        'xas_state': 'uncertain', 'xas_digest': 'digest', 'xas_seal': 'seal',
        'xas_error': safe_pac_error(SimpleNamespace(response=SimpleNamespace(status_code=400, json=lambda: {
            'message': 'CFDI49999 - Nuevo error', 'messageDetail': 'Revisa CampoNuevo'})))})
    second = broker._stamp_locked(env.cr.dbname, wallet.xas_rfc, test_key + ':unknown', 'Demo', b'fake', True)
    assert 'CampoNuevo' in second['error'] and 'Cómo corregirlo' in second['error']
    assert uncertain.xas_state == 'uncertain'
wallet.invalidate_recordset()
assert (wallet.xas_balance, wallet.xas_reserved, wallet.xas_consumed) == before
assert env['xas.sw.stamp']._fields['xas_error'].type == 'text'
assert env.ref('xas_sw_cfdi.action_stamps').view_mode == 'list,form'
assert 'xas_error_detail' in env['xas.sw.reconcile.wizard']._fields
print('CATALOG_ORM_STORED_DETAIL_RETRY_RELEASE_NO_NETWORK_OK')
