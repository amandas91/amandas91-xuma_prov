# -*- coding: utf-8 -*-

################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
from odoo import models, api

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    @api.model_create_multi
    def create(self, vals_list):
        Tax = self.env['account.tax']
        company = self.env.company

        # Impuesto 0% de COMPRA
        purchase_tax = Tax.search([
            ('amount', '=', 0.0),
            ('type_tax_use', '=', 'purchase'),
            ('company_id', '=', company.id),
        ], limit=1)

        # Impuesto 0% de VENTA
        sale_tax = Tax.search([
            ('amount', '=', 0.0),
            ('type_tax_use', '=', 'sale'),
            ('company_id', '=', company.id),
        ], limit=1)

        for vals in vals_list:
            # Los productos nuevos deben controlar existencias salvo que el
            # usuario seleccione expresamente que no son almacenables.
            vals.setdefault('is_storable', True)

            # Impuesto de compra
            if purchase_tax and not vals.get('supplier_taxes_id'):
                vals['supplier_taxes_id'] = [(6, 0, purchase_tax.ids)]

            # Impuesto de venta
            if sale_tax and not vals.get('taxes_id'):
                vals['taxes_id'] = [(6, 0, sale_tax.ids)]

        return super().create(vals_list)
