# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
"""Parche defensivo: DBs con modelos manuales (Studio) sin columnas nuevas de Odoo 19."""

from odoo import api, models


class IrModel(models.Model):
    _inherit = 'ir.model'

    @api.model
    def _instanciate_attrs(self, model_data):
        """Evita KeyError si faltan columnas nuevas (abstract, fold_name, etc.)."""
        return {
            '_name': model_data['model'],
            '_description': model_data['name'],
            '_module': False,
            '_custom': True,
            '_abstract': bool(model_data.get('abstract')),
            '_transient': bool(model_data.get('transient')),
            '_order': model_data.get('order') or 'id',
            '_fold_name': model_data.get('fold_name') or 'fold',
            '__doc__': model_data.get('info'),
        }
