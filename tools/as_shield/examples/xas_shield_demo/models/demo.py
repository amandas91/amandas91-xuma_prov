from odoo import fields, models

class XasShieldDemo(models.Model):
    _name = 'xas.shield.demo'
    _description = 'Prueba AS Shield'
    _rec_name = 'xas_name'
    xas_name = fields.Char('Nombre', required=True, default='Mi prueba de licencia')
    xas_quantity = fields.Float('Cantidad', default=2, help='Usa 2 para la primera prueba.')
    xas_unit_price = fields.Float('Precio unitario', default=150, help='Usa 150 para obtener un total de 300.')
    xas_total = fields.Float('Total calculado', readonly=True)

    def xas_action_calculate(self):
        # La importación diferida separa el cálculo del registro de modelos de Odoo.
        from .._xas_private import xas_run
        return xas_run(self.env, self)
