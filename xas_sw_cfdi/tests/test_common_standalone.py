"""Ejecutar directamente: no requiere Odoo ni credenciales."""
import hashlib
import hmac
import importlib.util
from pathlib import Path
import unittest
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location('sw_common', Path(__file__).parents[1] / 'models/common.py')
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)


class CommonTests(unittest.TestCase):
    def test_pac_error_has_no_remote_secrets(self):
        error = Exception('token-supersecreto')
        error.response = SimpleNamespace(status_code=400, json=lambda: {
            'message': 'CFDI40101 token-supersecreto <xml>', 'data': {'xml': 'privado'}})
        result = common.safe_pac_error(error)
        self.assertTrue(result.startswith('Respuesta SW HTTP 400 · CFDI40101.'))
        self.assertIn('Cómo corregirlo:', result)
        self.assertNotIn('supersecreto', result)
        self.assertNotIn('<xml>', result)
        self.assertNotIn('privado', common.safe_pac_error(ValueError('privado')))

    def test_catalogue_coverage_and_guidance(self):
        self.assertGreaterEqual(len(common.error_catalog()), 707)
        for code, entry in common.error_catalog().items():
            with self.subTest(code=code):
                error = Exception()
                error.response = SimpleNamespace(status_code=400, json=lambda: {'message': code + ' - ' + entry['message']})
                result = common.safe_pac_error(error)
                self.assertIn(entry['message'], result)
                self.assertIn('Cómo corregirlo:', result)
                self.assertTrue(entry['rule'])

    def test_details_unknown_codes_and_credentials(self):
        body = {'message': 'CFDI49999 - Validación nueva', 'messageDetail':
            'Receptor.Campo: valor incorrecto. token=PRIVADO password: "OCULTO" Bearer OPACO',
            'data': {'xml': '<cfdi secreto/>', 'token': 'SECRETO'}}
        error = Exception()
        error.response = SimpleNamespace(status_code=400, json=lambda: body)
        result = common.safe_pac_error(error)
        self.assertIn('CFDI49999', result)
        self.assertIn('Receptor.Campo: valor incorrecto', result)
        for secret in ('PRIVADO', 'OCULTO', 'OPACO', 'SECRETO', '<cfdi'):
            self.assertNotIn(secret, result)
        self.assertFalse(common.confirmed_receiver_rejection(error))

    def test_nested_detail_and_authorization_redaction(self):
        error = Exception()
        error.response = SimpleNamespace(status_code=400, json=lambda: {
            'message': 'CFDI40179', 'messageDetail': {'errors': ['Tasa incorrecta',
                'Authorization: Bearer OPAQUE-SECRET', '{"password": "HIDDEN"}'],
                'access_token': 'DO-NOT-SHOW'}})
        result = common.safe_pac_error(error)
        self.assertIn('Tasa incorrecta', result)
        for secret in ('OPAQUE-SECRET', 'HIDDEN', 'DO-NOT-SHOW'):
            self.assertNotIn(secret, result)

    def test_unreadable_and_non_dictionary_response(self):
        for body in (None, [], 'not-json'):
            error = Exception()
            error.response = SimpleNamespace(status_code=400, json=lambda: body)
            self.assertIn('no devolvió detalle legible', common.safe_pac_error(error))
        def invalid_json():
            raise ValueError('secret')
        error.response = SimpleNamespace(status_code=400, json=invalid_json)
        self.assertIn('no devolvió detalle legible', common.safe_pac_error(error))

    def test_explanation_never_expands_release_allowlist(self):
        for code in ('307', 'CFDI3307', 'AU2001', 'CFDI40101', 'CRP20101', 'CFDI40102'):
            error = Exception()
            error.response = SimpleNamespace(status_code=400, json=lambda: {'message': code, 'status': 'error', 'data': None})
            self.assertIn('Cómo corregirlo:', common.safe_pac_error(error))
            self.assertFalse(common.confirmed_receiver_rejection(error))

    def test_no_numeric_codes_from_http_or_data_values(self):
        error = Exception()
        error.response = SimpleNamespace(status_code=401, json=lambda: {'message': 'HTTP 401 no autorizado', 'messageDetail': 'Importe 307 pesos'})
        result = common.safe_pac_error(error)
        self.assertNotIn('FECHA401', result)
        self.assertNotIn('timbre previo', result)
        self.assertIn('Administración debe revisar autorización', result)

    def test_date_rejection_retains_historical_prefix(self):
        error = Exception()
        error.response = SimpleNamespace(status_code=400, json=lambda: {
            'status': 'error', 'message': '401 - El rango de la fecha de generación no debe de ser mayor a 72 horas',
            'messageDetail': 'Comprobante.Fecha: la fecha es posterior a la hora del servidor', 'data': None})
        self.assertTrue(common.safe_pac_error(error).startswith('Respuesta SW HTTP 400 · FECHA401.'))
        self.assertTrue(common.confirmed_receiver_rejection(error))

    def test_receiver_error_explains_correction_without_remote_data(self):
        error = Exception('private')
        error.response = SimpleNamespace(status_code=400, json=lambda: {
            'message': 'CFDI40145 secret-token <xml>'})
        result = common.safe_pac_error(error)
        self.assertIn('nombre fiscal del receptor', result)
        self.assertNotIn('secret-token', result)
        self.assertNotIn('<xml>', result)

    def test_auto_rejection_is_explicit_and_bounded(self):
        for status,body,expected in [(400,{'status':'error','message':'CFDI40145','data':None},True),(400,{'status':'error','message':'CFDI40161','data':None},True),(400,{'status':'error','message':'CFDI40179','data':None},True),(500,{'status':'error','message':'CFDI40145'},False),(400,{'status':'error','message':'CFDI40145','data':{'uuid':'exists'}},False),(400,{'status':'error','message':'CFDI33108'},False),(400,{},False)]:
            error=Exception()
            error.response=SimpleNamespace(status_code=status,json=lambda:body)
            self.assertEqual(common.confirmed_receiver_rejection(error),expected)
        self.assertFalse(common.confirmed_receiver_rejection(TimeoutError()))

    def test_sw_message_detail_is_not_lost(self):
        error=Exception()
        error.response=SimpleNamespace(status_code=400,json=lambda:{
            'status':'error','message':'La solicitud no es válida',
            'messageDetail':'CFDI40179 secret-token <xml>', 'data':None})
        result=common.safe_pac_error(error)
        self.assertIn('CFDI40179',result)
        self.assertNotIn('secret-token',result)
        self.assertNotIn('<xml>',result)
        self.assertTrue(common.confirmed_receiver_rejection(error))
        error.response=SimpleNamespace(status_code=400,json=lambda:{
            'status':'error','message':'La solicitud no es válida','messageDetail':'sin código','data':None})
        self.assertFalse(common.confirmed_receiver_rejection(error))

    def test_rfc(self):
        self.assertEqual(common.normalize_rfc(' eku9003173c9 '), 'EKU9003173C9')
        for value in ('', 'XAXX010101000', 'XEXX010101000', 'MXEKU9003173C9', 'foo'):
            with self.assertRaises(ValueError):
                common.normalize_rfc(value)

    def test_verified_payment(self):
        payment = dict(status='approved', external_reference='ref', currency_id='MXN',
            transaction_amount=50000, collector_id=42, live_mode=False, transaction_amount_refunded=0)
        self.assertTrue(common.payment_matches(payment, 'ref', 50000, True, '42'))
        for values in ({'status': 'pending'}, {'external_reference': 'other'}, {'currency_id': 'USD'},
                {'transaction_amount': 49999}, {'transaction_amount': 'no-es-importe'},
                {'collector_id': 43}, {'live_mode': True}, {'transaction_amount_refunded': 1}):
            self.assertFalse(common.payment_matches(dict(payment, **values), 'ref', 50000, True, '42'))

    def test_signature(self):
        secret, data_id, request_id, timestamp = 'secret-demo', '123', 'req', '1700000000'
        digest = hmac.new(secret.encode(), b'id:123;request-id:req;ts:1700000000;', hashlib.sha256).hexdigest()
        signature = 'ts=%s,v1=%s' % (timestamp, digest)
        self.assertTrue(common.valid_signature(secret, data_id, request_id, signature))
        self.assertFalse(common.valid_signature(secret, '124', request_id, signature))
        self.assertFalse(common.valid_signature('', data_id, request_id, signature))

    def test_checkout_hosts(self):
        self.assertEqual(common.checkout_url('https://sandbox.mercadopago.com.mx/checkout', True),
            'https://sandbox.mercadopago.com.mx/checkout')
        for url in ('http://www.mercadopago.com.mx/a', 'https://evil.invalid/a',
                'https://www.mercadopago.com.mx.evil.invalid/a', 'https://user@www.mercadopago.com.mx/a'):
            with self.assertRaises(ValueError):
                common.checkout_url(url)

    def test_checkout_route_matches_credential_type(self):
        preference = {
            'init_point': 'https://www.mercadopago.com.mx/checkout',
            'sandbox_init_point': 'https://sandbox.mercadopago.com.mx/checkout',
        }
        self.assertEqual(common.preference_checkout_url(preference, 'APP_USR-test', True), preference['init_point'])
        self.assertEqual(common.preference_checkout_url(preference, 'APP_USR-real', False), preference['init_point'])
        self.assertEqual(common.preference_checkout_url(preference, 'TEST-legacy', True), preference['sandbox_init_point'])
        for value in ('https://evil.invalid/checkout', 'https://sandbox.mercadopago.com.mx/checkout', None):
            with self.assertRaises(ValueError):
                common.preference_checkout_url(dict(preference, init_point=value), 'APP_USR-test', True)


if __name__ == '__main__':
    unittest.main()
