# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class TuErpSubscriptionPlan(models.Model):
    """Define los planes comerciales disponibles para las instancias de TU ERP."""

    _name = 'xas.tuerp.subscription.plan'
    _description = 'Plan de suscripción TU ERP'
    _order = 'xas_sequence, name'

    name = fields.Char(string='Nombre', required=True, translate=True)
    xas_code = fields.Char(string='Código', required=True, index=True)
    xas_sequence = fields.Integer(string='Secuencia', default=10)
    xas_level = fields.Integer(
        string='Nivel del plan', default=10, required=True, index=True,
        help='Los clientes solo pueden contratar planes con un nivel mayor al vigente.',
    )
    active = fields.Boolean(string='Activo', default=True)
    # Conservado para leer configuraciones anteriores a los precios por periodo.
    xas_price = fields.Monetary(string='Precio anterior', currency_field='xas_currency_id')
    xas_monthly_price = fields.Monetary(
        string='Precio mensual', currency_field='xas_currency_id', default=0,
    )
    xas_yearly_price = fields.Monetary(
        string='Precio anual', currency_field='xas_currency_id', default=0,
    )
    xas_billing_period = fields.Selection(
        [('monthly', 'Mensual'), ('yearly', 'Anual')],
        string='Periodicidad', required=True, default='monthly',
    )
    xas_billing_years = fields.Integer(
        string='Cantidad de años', default=1,
        help='Para planes anuales, indica cada cuántos años se realizará el cobro recurrente.',
    )
    xas_currency_id = fields.Many2one(
        'res.currency',
        string='Moneda',
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    xas_trial_days = fields.Integer(string='Días de prueba', default=15)
    xas_user_limit = fields.Integer(string='Límite de usuarios', default=1)
    xas_description = fields.Text(string='Descripción')
    xas_card_color = fields.Char(
        string='Color de la tarjeta', default='#20C8AD', required=True,
        help='Color hexadecimal utilizado en el catálogo, por ejemplo #20C8AD.',
    )
    xas_features = fields.Html(
        string='Incluye', translate=True,
        sanitize=True,
        help='Usa listas con viñetas para describir las características incluidas en el plan.',
    )

    def _price_for_period(self, billing_period):
        """Devuelve el precio vigente para el periodo solicitado."""
        self.ensure_one()
        if billing_period == 'yearly':
            return self.xas_yearly_price or 0
        return self.xas_monthly_price or self.xas_price or 0

    @api.constrains('xas_monthly_price', 'xas_yearly_price')
    def _check_period_prices(self):
        for plan in self:
            if plan.xas_monthly_price < 0 or plan.xas_yearly_price < 0:
                raise ValidationError('Los precios mensual y anual no pueden ser negativos.')

    @api.constrains('xas_card_color')
    def _check_xas_card_color(self):
        """Impide inyectar valores CSS distintos de un color hexadecimal."""
        for plan in self:
            if not re.fullmatch(r'#[0-9A-Fa-f]{6}', plan.xas_card_color or ''):
                raise ValidationError('El color de la tarjeta debe tener el formato hexadecimal #RRGGBB.')

    @api.constrains('xas_billing_period', 'xas_billing_years')
    def _check_xas_billing_years(self):
        """Exige una cantidad positiva de años para la recurrencia anual."""
        for plan in self:
            if plan.xas_billing_period == 'yearly' and plan.xas_billing_years < 1:
                raise ValidationError('La cantidad de años debe ser mayor a cero para un plan anual.')

    # El código es la referencia estable utilizada por integraciones y futuras reglas de facturación.
    _code_unique = models.Constraint(
        'unique(xas_code)',
        'El código del plan debe ser único.',
    )
    _level_unique = models.Constraint(
        'unique(xas_level)',
        'Cada plan debe tener un nivel diferente.',
    )
