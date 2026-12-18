"""Prueba de credenciales Checkout Pro; sin llamadas reales ni pagos."""
from types import SimpleNamespace
from unittest.mock import patch
from odoo.exceptions import UserError
assert env.cr.dbname=='ADMIN_TU_ERP'
orders=env['xas.sw.order']
def response(tags, identifier=42):
    return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'id':identifier,'tags':tags})
with patch('requests.request',return_value=response(['test_user'])) as request:
    orders._verify_seller_environment('APP_USR-demo','42',True)
    assert request.call_args.args[:2]==('GET','https://api.mercadopago.com/users/me')
    try:
        orders._verify_seller_environment('APP_USR-demo','42',False)
        raise AssertionError('Se permitió vendedor de prueba en producción')
    except UserError: pass
with patch('requests.request',return_value=response([])):
    orders._verify_seller_environment('APP_USR-demo','42',False)
    try:
        orders._verify_seller_environment('APP_USR-demo','42',True)
        raise AssertionError('Se permitió vendedor real en pruebas')
    except UserError: pass
with patch('requests.request',return_value=response(['test_user'],43)):
    try:
        orders._verify_seller_environment('APP_USR-demo','42',True)
        raise AssertionError('Se aceptó otro vendedor')
    except UserError: pass
env.cr.rollback()
print('SW_MP_APP_USR_TEST_AND_PRODUCTION_IDENTITY_GUARDS_OK')
