import base64

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestInitialImport(TransactionCase):

    def _csv(self, names, header='Nombre,Correo electrónico,Teléfono,Dirección,Ciudad,Código postal,RFC'):
        rows = [header] + [f'{name},,,,,,' for name in names]
        return base64.b64encode(('\n'.join(rows) + '\n').encode())

    def test_replacement_requires_new_confirmation(self):
        wizard = self.env['initial.config.wizard'].create({
            'current_step': 4,
            'proveedores_file': self._csv(['Proveedor anterior']),
            'proveedores_filename': 'anterior.csv',
        })
        wizard.action_finish()
        self.assertIn('1 proveedores', wizard.xas_import_preview)

        wizard.write({
            'proveedores_file': self._csv(['Proveedor nuevo A', 'Proveedor nuevo B']),
            'proveedores_filename': 'nuevo.csv',
        })
        with self.assertRaisesRegex(UserError, 'archivo cambió'):
            wizard.action_confirm_import()
        wizard.action_finish()
        self.assertIn('2 proveedores', wizard.xas_import_preview)
        wizard.action_confirm_import()
        self.assertFalse(self.env['res.partner'].search([('name', '=', 'Proveedor anterior')]))
        self.assertEqual(self.env['res.partner'].search_count([
            ('name', 'in', ['Proveedor nuevo A', 'Proveedor nuevo B']),
        ]), 2)

    def test_wrong_template_is_rejected_in_spanish(self):
        wizard = self.env['initial.config.wizard'].create({
            'current_step': 2,
            'clientes_file': self._csv(['Cliente'], header='Name,Email,Phone'),
            'clientes_filename': 'equivocado.csv',
        })
        with self.assertRaisesRegex(UserError, 'Descarga y llena la plantilla correcta'):
            wizard.action_next()
