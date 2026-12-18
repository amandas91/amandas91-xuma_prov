"""Regresión en la demo designada. Sin llamadas al PAC ni commits."""
from types import SimpleNamespace
from unittest.mock import patch
from decimal import Decimal
from datetime import datetime
from zoneinfo import ZoneInfo
from odoo.exceptions import AccessError
from odoo.addons.xas_sw_cfdi_client.models.demo import check_demo

assert env.cr.dbname == 'xas-tour-preview'
with patch('requests.sessions.Session.request', side_effect=AssertionError('No enviar solicitudes externas en esta regresión')):
    move = env['account.move']._prepare_sw_demo_invoice('ADMIN_TU_ERP')
    assert move.xas_sw_demo and move.state in ('draft', 'posted')
    assert move.currency_id.name == 'MXN' and move.amount_total == 1
    assert move.issuer_id.vat == 'EKU9003173C9' and move.issuer_id.registered
    assert move.issuer_id.service_id.sandbox_mode
    assert not move.cfdi_posted and not move.cfdi_document_id
    move._validate_invoice_cfdi_required_fields()
    assert env['account.move']._prepare_sw_demo_invoice('ADMIN_TU_ERP') == move
    notification = move.action_sw_validate_own_csd()
    assert notification['params']['type'] == 'success'
    cfdi = move._gather_invoice_cfdi_data()
    assert cfdi['Moneda'] == 'MXN'
    mexico_now = datetime.now(ZoneInfo('America/Mexico_City')).replace(tzinfo=None)
    assert abs((cfdi['Fecha'] - mexico_now).total_seconds()) < 5, 'La demo debe usar hora de expedición local, aunque el usuario no tenga zona'
    cfdi.sign(move.issuer_id.service_id._get_csd_signer(move.issuer_id))
    cfdi = cfdi.process()
    assert Decimal(cfdi['Total']) == 1 and cfdi['Sello']
    try:
        check_demo(SimpleNamespace(cr=SimpleNamespace(dbname='don-gio')))
        raise AssertionError('Se permitió preparar la prueba en producción')
    except AccessError:
        pass
env.cr.rollback()
print('SW_DEMO_INVOICE_CSD_LOCAL_SIGNING_NO_NETWORK_NO_DUPLICATION_PRODUCTION_DENIED_OK')
