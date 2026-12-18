from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestCertificateSetup(TransactionCase):
    def test_incomplete_draft_opens_but_cannot_activate(self):
        wizard = self.env['xas.tuerp.certificate.setup.wizard'].create({
            'issuer_name': False, 'fiscal_name': False, 'vat': False,
            'zip': False, 'tax_regime_id': False,
        })
        self.assertEqual(wizard._action_reopen()['res_id'], wizard.id)
        wizard.action_next()
        self.assertEqual(wizard.current_step, 2)
        wizard.current_step = 3
        with self.assertRaises(UserError):
            wizard.action_next()
        self.assertEqual(wizard.current_step, 3)
        with self.assertRaises(UserError):
            wizard.action_finish()

    def test_whitespace_is_not_fiscal_data(self):
        wizard = self.env['xas.tuerp.certificate.setup.wizard'].create({
            'vat': '   ', 'zip': '   ', 'tax_regime_id': False,
        })
        with self.assertRaises(UserError):
            wizard._check_fiscal_data()
