import unittest
from tour_browser_policy import allow_request, selector_kind
import json


class BrowserPolicyTest(unittest.TestCase):
    origin = 'https://xas-tour-preview.analyticaspace.online'
    login = origin + '/xas/access?token=not-a-real-token'

    def allow(self, path, method='GET', params=None):
        return allow_request(self.origin + path, method,
            json.dumps({'params': params or {}}), self.origin, self.login)

    def test_write_and_foreign_requests_blocked(self):
        for method in ('create', 'write', 'unlink', 'action_confirm', 'button_confirm',
                       'action_post', 'action_send_mail', 'sudo', 'web_save'):
            self.assertFalse(self.allow('/web/dataset/call_kw/purchase.order/' + method, 'POST',
                                       {'model': 'purchase.order', 'method': method}))
        self.assertFalse(allow_request('https://tuerp.analyticaspace.online/tu_erp', 'GET', None, self.origin, self.login))
        self.assertFalse(self.allow('/web/database/backup', 'POST'))
        self.assertFalse(self.allow('/xas/access?token=other'))
        self.assertFalse(self.allow('/web/action/run', 'POST'))
        self.assertFalse(self.allow('/mail/action', 'POST'))
        self.assertTrue(self.allow('/mail/data', 'POST'))

    def test_reads_and_navigation(self):
        self.assertTrue(self.allow('/web/dataset/call_kw/xas.user.connection/get_session_inactivity_minutes',
            'POST', {'model': 'xas.user.connection', 'method': 'get_session_inactivity_minutes'}))
        self.assertTrue(self.allow('/web/dataset/call_kw/purchase.order/web_read', 'POST',
                                  {'model': 'purchase.order', 'method': 'web_read'}))
        self.assertTrue(self.allow('/tu_erp/action-535'))
        self.assertTrue(self.allow('/web/assets/a/test.js'))
        self.assertEqual(selector_kind('.o_form_view .o_field_widget[name="partner_id"]'), 'field')
        for invalid in ('.o_form_button_save', 'body', 'button', '[onclick]', 'a[href]'):
            with self.assertRaises(ValueError):
                selector_kind(invalid)


if __name__ == '__main__':
    unittest.main()
