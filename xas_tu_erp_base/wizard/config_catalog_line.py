# -*- coding: utf-8 -*-
from odoo import fields, models


class InitialConfigCatalogLine(models.TransientModel):
    _name = 'initial.config.catalog.line'
    _description = 'Producto de catálogo precargado'
    _order = 'id'

    wizard_id = fields.Many2one('initial.config.wizard', required=True, ondelete='cascade')
    selected = fields.Boolean('Incluir', default=True)
    name = fields.Char('Producto', required=True)
    reference = fields.Char('Referencia', required=True)
    category = fields.Char('Categoría')
    tax_rate = fields.Float('IVA %')
    price = fields.Float('Precio', digits='Product Price')
    cost = fields.Float('Costo', digits='Product Price')
    supplier = fields.Char('Proveedor')
    unit = fields.Char('Unidad')
    barcode = fields.Char('Código de barras')
