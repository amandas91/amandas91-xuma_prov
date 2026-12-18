"""Exercise the real funding-selection method without Odoo or provider traffic."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

source = Path(__file__).parents[1] / 'xas_app_credits/models/stamping.py'
method = next(n for c in ast.parse(source.read_text()).body if isinstance(c, ast.ClassDef) and c.name == 'Broker'
              for n in c.body if isinstance(n, ast.FunctionDef) and n.name == '_stamp')

class Parent:
    def _stamp(self, *args, **kwargs):
        self.sent += 1
        return {'uuid': 'QA-provider-not-called'}
    def with_context(self, **kwargs):
        self.context = kwargs
        return self

namespace = {'Parent': Parent, 'UserError': ValueError}
module = ast.Module(body=[ast.ClassDef(name='Broker', bases=[ast.Name(id='Parent', ctx=ast.Load())],
    keywords=[], body=[method], decorator_list=[])], type_ignores=[])
exec(compile(ast.fix_missing_locations(module), str(source), 'exec'), namespace)
Broker = namespace['Broker']

class Model:
    def __init__(self, value): self.value = value
    def search(self, *args, **kwargs): return self.value
    def _locked(self, *args): return self.value
    def __bool__(self): return False
    def _quote(self, *args, **kwargs): return {'token':'QA-new-consent','units':3}

class FundingTests(unittest.TestCase):
    def broker(self, balance=2, job=False, valid=False, blocked=False):
        broker = Broker(); broker.sent = 0
        wallet = SimpleNamespace(id=1, xas_balance=balance, xas_blocked=blocked,
            xas_environment='test', xas_rfc='EKU9003173C9')
        broker._wallet = lambda *args: wallet
        broker.env = {
            'xas.sw.stamp': Model(job),
            'xas.app.credit.tariff': Model(SimpleNamespace(units=3)),
            'xas.app.credit.wallet': Model(SimpleNamespace(balance=50, blocked=False)),
            'xas.app.credit.quote': Model(SimpleNamespace(id=9, _valid_for=lambda *args: valid)),
            'xas.app.credit.use': Model(None),
        }
        class Env(dict): context = {}
        broker.env = Env(broker.env)
        return broker
    def stamp(self, broker, **kwargs):
        return broker._stamp('qa','EKU9003173C9','account.move:1','QA',b'no-xml-submitted',True,**kwargs)
    def test_package_requires_notice_then_uses_package(self):
        broker=self.broker()
        self.assertEqual(self.stamp(broker)['package_confirmation']['available'],2)
        self.assertEqual(broker.sent,0)
        self.assertIn('uuid',self.stamp(broker,package_confirmed=True))
        self.assertEqual(broker.sent,1)
    def test_exhausted_package_consent_never_authorizes_credits(self):
        broker=self.broker(balance=0)
        result=self.stamp(broker,package_confirmed=True)
        self.assertEqual(result['credit_confirmation']['units'],3)
        self.assertEqual(broker.sent,0)
    def test_current_credit_quote_required(self):
        broker=self.broker(balance=0,valid=True)
        self.assertIn('uuid',self.stamp(broker,credit_token='QA-confirmed'))
        broker=self.broker(balance=0,valid=False)
        self.assertIn('credit_confirmation',self.stamp(broker,credit_token='QA-stale'))
        self.assertEqual(broker.sent,0)
    def test_test_credits_skip_available_package_and_require_quote(self):
        broker = self.broker(balance=10)
        quote = self.stamp(broker, test_funding='credits')['credit_confirmation']
        self.assertTrue(quote['test_funding_selected'])
        self.assertEqual(broker.sent, 0)
        broker = self.broker(balance=10, valid=True)
        self.assertIn('uuid', self.stamp(broker, test_funding='credits', credit_token='QA-consent'))
        self.assertTrue(broker.context['xas_credit_force_test_funding'])

    def test_test_stamps_do_not_silently_fall_back_to_credits(self):
        broker = self.broker(balance=0)
        with self.assertRaises(ValueError): self.stamp(broker, test_funding='stamps')
        self.assertEqual(broker.sent, 0)

    def test_explicit_selection_is_rejected_in_production(self):
        broker = self.broker()
        for funding in ('stamps', 'credits', 'invalid'):
            with self.assertRaises(ValueError):
                broker._stamp('qa','RFC','key','QA',b'not-sent',False,test_funding=funding)
        self.assertEqual(broker.sent, 0)

    def test_retries_keep_existing_path(self):
        broker=self.broker(job=SimpleNamespace(xas_rejection_confirmed=False))
        self.assertIn('uuid',self.stamp(broker))
    def test_blocked_and_wrong_environment_do_not_submit(self):
        for broker in (self.broker(blocked=True),self.broker()):
            if not broker._wallet().xas_blocked:broker._wallet().xas_environment='production'
            with self.assertRaises(ValueError):self.stamp(broker,package_confirmed=True)
            self.assertEqual(broker.sent,0)

if __name__ == '__main__': unittest.main()
