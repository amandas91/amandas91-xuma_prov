# -*- coding: utf-8 -*-

from odoo import fields, models


class TuErpDatabaseDeletionReason(models.Model):
    _name = 'xas.tuerp.database.deletion.reason'
    _description = 'Motivo de eliminación de base TU ERP'
    _order = 'sequence, name'

    name = fields.Char(string='Motivo', required=True, translate=True)
    xas_code = fields.Char(string='Código', required=True, index=True)
    xas_description = fields.Text(string='Descripción')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _code_unique = models.Constraint('unique(xas_code)', 'El código del motivo debe ser único.')
