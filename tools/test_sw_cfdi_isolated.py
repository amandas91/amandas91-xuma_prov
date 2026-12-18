"""Sólo base desechable. Sin solicitudes reales a SW, MP ni modificaciones productivas."""
from types import SimpleNamespace
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from odoo import api, SUPERUSER_ID
from odoo.modules.registry import Registry
from odoo.exceptions import AccessError, UserError
from odoo.addons.xas_sw_cfdi.models.broker import pac_registry, xml_identity

assert env.cr.dbname.startswith('xas_sw_test_'), 'Sólo base de pruebas desechable'
module = env['ir.module.module'].search([('name', '=', 'xas_sw_cfdi')], limit=1)
assert module.state == 'installed' and not module.auto_install
client_module = env['ir.module.module'].search([('name', '=', 'xas_sw_cfdi_client')], limit=1)
assert client_module.state == 'installed' and client_module.auto_install
for action in (module.button_uninstall, module.button_immediate_uninstall):
    try:
        action()
        raise AssertionError('Se permitió quitar un componente obligatorio')
    except UserError as error:
        assert 'obligatorio' in str(error)
network_guard = patch('requests.sessions.Session.request', side_effect=AssertionError('Red externa bloqueada en regresión'))
network_guard.start()
params = env['ir.config_parameter'].sudo()
params.set_param('xas_sw_cfdi.central_db', env.cr.dbname)
params.set_param('xas_sw_cfdi.environment', 'test')
params.set_param('xas_sw_cfdi.test.token', 'TOKEN-FICTICIO-SIN-ACCESO')
broker = env['xas.sw.broker']
orders = env['xas.sw.order']
plan = env['xas.sw.plan'].create({'name': 'Prueba · 10 mil', 'xas_quantity': 10000, 'xas_price': 50000})
receipt = env['xas.sw.receipt'].create({'name': 'TEST-SW-100000', 'xas_quantity': 100000})
receipt.action_post()
receipt.action_post()
stock = env['xas.sw.stock']._locked('test')
assert stock.xas_purchased == 100000
wallet = broker._wallet(env.cr.dbname, 'EKU9003173C9')
assert wallet == broker._wallet(env.cr.dbname, ' eku9003173c9 ')
assert wallet != env['xas.sw.wallet']._get('otra-base-demo', 'EKU9003173C9', 'test')
assert wallet != env['xas.sw.wallet']._get(env.cr.dbname, 'AAA010101AAA', 'test')
config = ('TEST-FAKE', 'https://example.invalid', '42', True)
preference = {'id': 'FAKE-PREF', 'sandbox_init_point': 'https://sandbox.mercadopago.com.mx/test'}
with patch.object(type(orders), '_configuration', return_value=config), patch.object(type(orders), '_request', return_value=preference):
    checkout = orders._new_checkout(wallet, plan)
assert checkout['target'] == 'new'
order = orders.search([('xas_wallet_id', '=', wallet.id)], limit=1)
payment = dict(id=123, status='approved', external_reference=order.xas_reference, currency_id='MXN',
    transaction_amount=50000, collector_id=42, live_mode=False, transaction_amount_refunded=0)
with patch.object(type(orders), '_request', return_value=dict(payment, transaction_amount=1)):
    orders._reconcile_payment('123')
assert wallet.xas_balance == 0
with patch.object(type(orders), '_request', return_value=payment):
    orders._reconcile_payment('123')
    orders._reconcile_payment('123')
assert wallet.xas_balance == 10000 and order.xas_state == 'credited'
assert env['xas.sw.ledger'].search_count([('xas_key', '=', 'payment:123')]) == 1
try:
    wallet.write({'xas_balance': 999999})
    raise AssertionError('Se pudo falsificar saldo')
except AccessError:
    pass

plain = b'<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Version="4.0" Fecha="2026-10-22T10:00:00" FormaPago="01" SubTotal="1" Moneda="MXN" Total="1" TipoDeComprobante="I" Exportacion="01" MetodoPago="PUE" LugarExpedicion="64000" NoCertificado="00001000000000000000" Certificado="Y2VydA==" Sello="c2VsbG8="><cfdi:Emisor Rfc="EKU9003173C9" Nombre="ESCUELA KEMPER URGATE" RegimenFiscal="601"/><cfdi:Receptor Rfc="AAA010101AAA" Nombre="RECEPTOR DEMO" DomicilioFiscalReceptor="64000" RegimenFiscalReceptor="601" UsoCFDI="G03"/><cfdi:Conceptos><cfdi:Concepto ClaveProdServ="01010101" Cantidad="1" ClaveUnidad="H87" Descripcion="Prueba" ValorUnitario="1" Importe="1" ObjetoImp="01"/></cfdi:Conceptos></cfdi:Comprobante>'
stamped = plain.replace(b'</cfdi:Comprobante>', b'<cfdi:Complemento><tfd:TimbreFiscalDigital xmlns:tfd="http://www.sat.gob.mx/TimbreFiscalDigital" Version="1.1" FechaTimbrado="2026-10-22T10:00:01" RfcProvCertif="AAA010101AAA" NoCertificadoSAT="00001000000000000000" SelloSAT="c2VsbG8=" UUID="12345678-1234-1234-1234-123456789012" SelloCFD="c2VsbG8="/></cfdi:Complemento></cfdi:Comprobante>')
document = SimpleNamespace(xml=stamped, pdf=None, document_id='12345678-1234-1234-1234-123456789012')
try:
    xml_identity(stamped)
    raise AssertionError('Se aceptó volver a enviar un XML ya timbrado')
except UserError:
    pass
try:
    broker._stamp(env.cr.dbname, wallet.xas_rfc, 'wrong-environment', 'Empresa A', plain, False)
    raise AssertionError('Se mezclaron pruebas y producción')
except UserError:
    pass
calls = []
def stamp(*args, **kwargs):
    calls.append(kwargs)
    return document
pac = SimpleNamespace(stamp=stamp)
with patch.object(pac_registry, 'build_pac', return_value=pac), patch('requests.request', side_effect=AssertionError('Red bloqueada')):
    result = broker._stamp(env.cr.dbname, wallet.xas_rfc, 'account.move:test1', 'Empresa A', plain, True)
    assert result.get('uuid') and len(calls) == 1, result
    again = broker._stamp(env.cr.dbname, wallet.xas_rfc, 'account.move:test1', 'Empresa A', plain, True)
    assert again['uuid'] == result['uuid'] and len(calls) == 1
    changed = broker._stamp(env.cr.dbname, wallet.xas_rfc, 'account.move:test1', 'Empresa A', plain.replace(b'Total="1"', b'Total="2"'), True)
    assert changed.get('error') and len(calls) == 1
wallet.invalidate_recordset()
stock.invalidate_recordset()
assert (wallet.xas_balance, wallet.xas_reserved, wallet.xas_consumed) == (9999, 0, 1)
assert (stock.xas_purchased, stock.xas_reserved, stock.xas_consumed) == (100000, 0, 1)
env['xas.sw.stamp'].search([('xas_key', '=', 'account.move:test1')])._complete(document, 'c2VsbG8=')
wallet.invalidate_recordset()
assert wallet.xas_consumed == 1  # Una confirmación repetida también es idempotente.
# La cancelación nunca acredita un timbre de regreso.
before_cancel = (wallet.xas_balance, wallet.xas_reserved, wallet.xas_consumed)
with patch.object(pac_registry, 'build_pac', return_value=SimpleNamespace(cancel=lambda *a, **k: SimpleNamespace(code='201', acuse=None))):
    broker._cancel(env.cr.dbname, wallet.xas_rfc, result['uuid'], '02')
wallet.invalidate_recordset()
assert before_cancel == (wallet.xas_balance, wallet.xas_reserved, wallet.xas_consumed)
env.cr.commit()
# Dos solicitudes del mismo documento no producen dos llamadas al PAC.
entered, release = Event(), Event()
concurrent_calls = []
concurrent_xml = stamped.replace(b'12345678-1234-1234-1234-123456789012', b'22345678-1234-1234-1234-123456789012')
def delayed_stamp(*args, **kwargs):
    concurrent_calls.append(1)
    entered.set()
    assert release.wait(15)
    return SimpleNamespace(xml=concurrent_xml, pdf=None, document_id='22345678-1234-1234-1234-123456789012')
def concurrent_request():
    with Registry(env.cr.dbname).cursor() as cursor:
        other = api.Environment(cursor, SUPERUSER_ID, {})
        answer = other['xas.sw.broker']._stamp(env.cr.dbname, 'EKU9003173C9', 'account.move:concurrent', 'Empresa A', plain, True)
        cursor.commit()
        return answer
with patch.object(pac_registry, 'build_pac', return_value=SimpleNamespace(stamp=delayed_stamp)):
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(concurrent_request)
        assert entered.wait(15)
        try:
            second = executor.submit(concurrent_request).result(timeout=15)
            assert second.get('error')
        finally:
            release.set()
        assert first.result(timeout=15).get('uuid')
assert len(concurrent_calls) == 1
wallet.invalidate_recordset()
assert (wallet.xas_balance, wallet.xas_reserved, wallet.xas_consumed) == (9998, 0, 2)
with patch.object(pac_registry, 'build_pac', return_value=SimpleNamespace(stamp=lambda *a, **k: (_ for _ in ()).throw(TimeoutError()))):
    result = broker._stamp(env.cr.dbname, wallet.xas_rfc, 'account.move:test2', 'Empresa A', plain, True)
    assert result.get('error')
with patch.object(pac_registry, 'build_pac', side_effect=AssertionError('No reenviar')):
    assert broker._stamp(env.cr.dbname, wallet.xas_rfc, 'account.move:test2', 'Empresa A', plain, True).get('error')
wallet.invalidate_recordset()
assert (wallet.xas_balance, wallet.xas_reserved, wallet.xas_consumed) == (9997, 1, 2)
assert env['xas.sw.stamp'].search([('xas_key', '=', 'account.move:test2')]).xas_state == 'uncertain'
recovery_uuid = '32345678-1234-1234-1234-123456789012'
recovery_xml = stamped.replace(b'12345678-1234-1234-1234-123456789012', recovery_uuid.encode())
with patch.object(pac_registry, 'build_pac', return_value=SimpleNamespace(recover=lambda *a, **k: {'data': {'cfdi': recovery_xml.decode()}})):
    env['xas.sw.stamp'].search([('xas_key', '=', 'account.move:test2')])._recover_uuid(recovery_uuid)
wallet.invalidate_recordset()
assert (wallet.xas_balance, wallet.xas_reserved, wallet.xas_consumed) == (9997, 0, 3)
try:
    broker._owned_stamp('otra-base-demo', wallet.xas_rfc, result.get('uuid', 'NO'))
    raise AssertionError('Se permitió consultar otra base')
except AccessError:
    pass
with patch.object(type(orders), '_request', return_value=dict(payment, status='refunded', transaction_amount_refunded=50000)):
    orders._reconcile_payment('123')
assert wallet.xas_blocked and order.xas_state == 'review'
assert wallet.xas_consumed == 3  # Ni un reembolso comercial ni cancelar regresa el consumo fiscal.
env.company.write({'country_id': env.ref('base.mx').id, 'vat': 'EKU9003173C9'})
params.set_param('xas_sw_cfdi.enabled', 'True')
env.cr.commit()
portal = env['xas.sw.purchase.wizard'].create({'xas_company_id': env.company.id})
assert (portal.xas_balance, portal.xas_reserved, portal.xas_consumed) == (9997, 0, 3)
assert portal._plans()
second_company = env['res.company'].create({'name': 'Empresa B · mismo RFC', 'country_id': env.ref('base.mx').id, 'vat': 'EKU9003173C9'})
env.cr.commit()
allowed_client = env['xas.sw.client'].with_context(allowed_company_ids=[env.company.id, second_company.id])
shared = allowed_client._call('catalogue', second_company)
assert (shared['balance'], shared['consumed']) == (9997, 3)
print('SW_CFDI_ISOLATED_LEDGER_PAYMENTS_IDEMPOTENCY_TIMEOUT_SECURITY_OK')
print('SW_CFDI_REQUIRED_INSTALLATION_AND_UNINSTALL_GUARD_OK')
