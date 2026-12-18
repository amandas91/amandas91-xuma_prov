"""Standalone route regressions, executing the actual model method without Odoo."""
import ast
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
import unittest

source = Path(__file__).parents[1] / 'xas_tu_erp_administrator/models/mercado_pago_transaction.py'
tree = ast.parse(source.read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_preference_checkout_url')
method.decorator_list = []
namespace = {'urlsplit': urlsplit, 'ValidationError': ValueError}
exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), 'exec'), namespace)
route = namespace['_preference_checkout_url']

class RouteTests(unittest.TestCase):
    def subject(self, token='APP_USR-test', sandbox=True, seller=None):
        params = SimpleNamespace(sudo=lambda: params, get_param=lambda *args: str(sandbox))
        return SimpleNamespace(env={'ir.config_parameter': params},
            _configuration=lambda: (token, 'https://example.invalid'),
            _api_request=lambda *args: seller or {'id': 42, 'tags': ['test_user']})

    def preference(self, **overrides):
        return dict({'collector_id': 42, 'init_point': 'https://www.mercadopago.com.mx/checkout',
            'sandbox_init_point': 'https://sandbox.mercadopago.com.mx/checkout'}, **overrides)

    def test_routes(self):
        for token, sandbox, key in [('APP_USR-test', True, 'init_point'),
                ('APP_USR-live', False, 'init_point'), ('TEST-legacy', True, 'sandbox_init_point')]:
            with self.subTest(token=token, sandbox=sandbox):
                self.assertEqual(route(self.subject(token, sandbox), self.preference()), self.preference()[key])

    def test_test_mode_rejects_real_seller_and_other_collector(self):
        for seller in ({'id':42, 'tags':[]}, {'id':43, 'tags':['test_user']}):
            with self.subTest(seller=seller), self.assertRaises(ValueError):
                route(self.subject(seller=seller), self.preference())

    def test_hosts_and_missing_url_fail_closed(self):
        for url in (None, 'http://www.mercadopago.com.mx/pay', 'https://evil.invalid/pay',
                'https://www.mercadopago.com.mx.evil.invalid/pay',
                'https://user@www.mercadopago.com.mx/pay', 'https://sandbox.mercadopago.com.mx/pay'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                route(self.subject(), self.preference(init_point=url))

    def test_credentials_must_match_environment(self):
        for token, sandbox in [('TEST-legacy',False), ('invalid',True)]:
            with self.subTest(token=token), self.assertRaises(ValueError):
                route(self.subject(token,sandbox), self.preference())

if __name__ == '__main__':
    unittest.main()
