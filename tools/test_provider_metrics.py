"""Parser puro: no requiere servidor ni consume cuota."""
import importlib.util
from pathlib import Path
from datetime import datetime
import unittest

spec = importlib.util.spec_from_file_location('metrics', Path(__file__).resolve().parents[1] /
    'xas_as_ai_agent/models/provider_metrics.py')
metrics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(metrics)


class MetricsTest(unittest.TestCase):
    now = datetime(2026, 10, 20, 12)

    def test_fractional_percentage(self):
        self.assertEqual(metrics.consumed_percent(1000, 999), .1)
        self.assertEqual(metrics.consumed_percent(1000, 0), 100)
        self.assertIsNone(metrics.consumed_percent(None, 0))
        self.assertIsNone(metrics.consumed_percent(0, 0))

    def test_duration_and_missing_data(self):
        self.assertEqual(metrics.duration('2m59.56s'), 179.56)
        self.assertEqual(metrics.duration('1h2m3s'), 3723)
        self.assertEqual(metrics.duration('500ms'), .5)
        self.assertIsNone(metrics.duration('tomorrow'))
        self.assertIsNone(metrics.nonnegative(-1))
        self.assertIsNone(metrics.nonnegative(True))
        data = metrics.snapshot({}, self.now)
        self.assertIsNone(data['tokens_remaining'])
        self.assertIsNone(data['requests_limit'])

    def test_headers_and_zero(self):
        data = metrics.snapshot({'X-RateLimit-Limit-Requests': '1000',
            'X-RateLimit-Remaining-Requests': '0', 'x-ratelimit-reset-requests': '2m59.56s',
            'x-ratelimit-limit-tokens': '8000', 'x-ratelimit-remaining-tokens': '3500'}, self.now)
        self.assertEqual(data['requests_limit'], 1000)
        self.assertEqual(data['requests_remaining'], 0)
        self.assertEqual(data['blocked_until'], '2026-10-20 12:03:00')
        self.assertEqual(data['tokens_remaining'], 3500)
        self.assertIsNone(data['tokens_reset'])

    def test_retry_and_scope(self):
        data = metrics.snapshot({'retry-after': '2'}, self.now, 429,
            {'code': 'rate_limit_exceeded', 'message': 'Please try again in 1h2m3.2s.'})
        self.assertEqual(data['blocked_until'], '2026-10-20 13:02:04')
        self.assertFalse(data['organization_blocked'])
        data = metrics.snapshot({}, self.now, 402, {'code': 'insufficient_quota'})
        self.assertTrue(data['organization_blocked'])
        self.assertEqual(data['blocked_until'], '2026-10-20 12:01:00')
        data = metrics.snapshot({'retry-after': 'Tue, 20 Oct 2026 12:02:00 GMT'}, self.now, 429)
        self.assertEqual(data['blocked_until'], '2026-10-20 12:02:00')


if __name__ == '__main__':
    unittest.main()
