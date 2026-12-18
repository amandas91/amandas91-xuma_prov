# -*- coding: utf-8 -*-

import logging

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


_logger = logging.getLogger(__name__)


class PlanUpdateWizard(models.TransientModel):
    _name = 'xas.tuerp.plan.update.wizard'
    _description = 'Actualizar plan TU ERP'

    _PAYMENT_METHODS = [
        ('mercado_pago_checkout', 'Mercado Pago - Checkout Pro'),
        ('mercado_pago_subscription', 'Mercado Pago - Suscripción automática'),
    ]

    xas_step = fields.Selection([('payment', 'Metodo de pago'), ('plan', 'Plan')], default='plan', required=True)
    xas_payment_method = fields.Selection(
        selection=_PAYMENT_METHODS,
        string='Metodo de pago', default='mercado_pago_checkout', required=True,
    )
    xas_authorize_recurring = fields.Boolean(
        string='Autorizo el cargo recurrente',
        help=(
            'Mercado Pago realizará automáticamente los cobros futuros según la '
            'periodicidad del plan. Es obligatorio aceptar antes de pagar y puedes '
            'desactivar después la renovación automática desde Actualizar plan.'
        ),
    )
    xas_billing_period = fields.Selection(
        [('monthly', 'Mensual'), ('yearly', 'Anual')],
        string='Periodo de pago', default='monthly', required=True,
    )
    xas_plan_line_ids = fields.One2many(
        'xas.tuerp.plan.update.option', 'xas_wizard_id', string='Planes disponibles', readonly=True,
    )
    @api.model
    def action_open(self):
        wizard = self.create({'xas_step': 'plan'})
        wizard._load_plans()
        return wizard._action_reopen()

    def _action_reopen(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': 'Actualizar plan', 'res_model': self._name,
            'res_id': self.id, 'view_mode': 'form', 'views': [(False, 'form')], 'target': 'new',
        }

    @api.model
    def _billing_label(self, billing_period, billing_years, recurring=False):
        billing_years = billing_years or 1
        if not recurring:
            if billing_period == 'yearly':
                return (
                    'pago único · vigencia 1 año'
                    if billing_years == 1
                    else 'pago único · vigencia %s años' % billing_years
                )
            return 'pago único · vigencia 1 mes'
        if billing_period == 'yearly':
            if billing_years == 1:
                return 'cargo anual automático · vigencia 1 año'
            return 'cargo cada %s años · vigencia %s años' % (
                billing_years, billing_years,
            )
        return 'cargo mensual automático · vigencia 1 mes'

    def _load_plans(self):
        self.ensure_one()
        plans = self.env['xas.user.connection']._admin_available_plans(self.env.cr.dbname)
        self.xas_plan_line_ids.unlink()
        option_values = []
        for plan in plans:
            billing_period = self.xas_billing_period
            billing_years = 1
            monthly_price = plan.get('monthly_price') or 0
            yearly_price = plan.get('yearly_price') or 0
            option_values.append({
                'xas_wizard_id': self.id,
                'xas_plan_code': plan['code'],
                'xas_name': plan['name'],
                'xas_description': plan.get('description'),
                'xas_color': plan.get('color') or '#20C8AD',
                'xas_features': plan.get('features'),
                'xas_monthly_price': monthly_price,
                'xas_yearly_price': yearly_price,
                'xas_price': yearly_price if billing_period == 'yearly' else monthly_price,
                'xas_currency_code': plan['currency'],
                'xas_currency_symbol': plan.get('currency_symbol') or '$',
                'xas_billing_period': billing_period,
                'xas_billing_years': billing_years,
                'xas_billing_label': self._billing_label(
                    billing_period, billing_years, True,
                ),
            })
        self.env['xas.tuerp.plan.update.option'].create(option_values)
        self.xas_step = 'plan'

    def action_next(self):
        self.ensure_one()
        self._load_plans()
        return self._action_reopen()

    def action_previous(self):
        self.ensure_one()
        self.xas_step = 'payment'
        return self._action_reopen()

    @api.onchange('xas_authorize_recurring')
    def _onchange_xas_authorize_recurring(self):
        for wizard in self:
            wizard.xas_payment_method = (
                'mercado_pago_subscription'
                if wizard.xas_authorize_recurring
                else 'mercado_pago_checkout'
            )
            for option in wizard.xas_plan_line_ids:
                option.xas_billing_label = wizard._billing_label(
                    option.xas_billing_period,
                    option.xas_billing_years,
                    True,
                )

    @api.onchange('xas_billing_period')
    def _onchange_xas_billing_period(self):
        for wizard in self:
            for option in wizard.xas_plan_line_ids:
                option.xas_billing_period = wizard.xas_billing_period
                option.xas_billing_years = 1
                option.xas_price = (
                    option.xas_yearly_price
                    if wizard.xas_billing_period == 'yearly'
                    else option.xas_monthly_price
                )
                option.xas_billing_label = wizard._billing_label(
                    wizard.xas_billing_period, 1, True,
                )


class PlanUpdateOption(models.TransientModel):
    _name = 'xas.tuerp.plan.update.option'
    _description = 'Opcion de plan TU ERP'
    _order = 'id'

    xas_wizard_id = fields.Many2one('xas.tuerp.plan.update.wizard', required=True, ondelete='cascade')
    xas_plan_code = fields.Char(required=True, readonly=True)
    xas_name = fields.Char(string='Plan', required=True, readonly=True)
    xas_description = fields.Text(string='Descripcion', readonly=True)
    xas_color = fields.Char(string='Color', readonly=True)
    xas_features = fields.Html(string='Incluye', readonly=True, sanitize=True)
    xas_price = fields.Float(string='Precio', readonly=True)
    xas_monthly_price = fields.Float(string='Precio mensual', readonly=True)
    xas_yearly_price = fields.Float(string='Precio anual', readonly=True)
    xas_monthly_equivalent = fields.Float(
        string='Equivalente mensual', compute='_compute_annual_savings', digits=(16, 2),
    )
    xas_discount_percent = fields.Float(
        string='Descuento anual', compute='_compute_annual_savings', digits=(16, 1),
    )
    xas_currency_code = fields.Char(string='Moneda', readonly=True)
    xas_currency_symbol = fields.Char(string='Simbolo', readonly=True)
    xas_billing_period = fields.Selection(
        [('monthly', 'Mensual'), ('yearly', 'Anual')], string='Periodicidad', readonly=True,
    )
    xas_billing_years = fields.Integer(string='Cantidad de años', readonly=True, default=1)
    xas_billing_label = fields.Char(string='Frecuencia de cobro', readonly=True)

    @api.depends('xas_monthly_price', 'xas_yearly_price', 'xas_billing_period')
    def _compute_annual_savings(self):
        for option in self:
            annual = option.xas_yearly_price
            twelve_months = option.xas_monthly_price * 12
            option.xas_monthly_equivalent = annual / 12 if annual > 0 else 0
            option.xas_discount_percent = (
                round(100 * (twelve_months - annual) / twelve_months, 1)
                if option.xas_billing_period == 'yearly' and twelve_months > annual > 0
                else 0
            )

    def _start_checkout(self, force_new_subscription=False):
        """Create the selected checkout, asking before replacing a pending subscription."""
        self.ensure_one()
        if not self.xas_wizard_id.xas_authorize_recurring:
            raise ValidationError(
                'Debes aceptar el cargo recurrente automático para continuar con el pago.'
            )
        checkout = self.env['xas.user.connection']._admin_create_checkout(
            self.env.cr.dbname,
            {
                'plan_code': self.xas_plan_code,
                'billing_period': self.xas_wizard_id.xas_billing_period,
                'payment_flow': 'subscription',
                'recurring_authorized': True,
                'force_new_subscription': force_new_subscription,
                'requested_by_name': self.env.user.name,
                'requested_by_login': self.env.user.login,
                'requested_by_email': self.env.user.email or self.env.user.partner_id.email,
            },
        )
        if checkout and checkout.get('confirmation_required'):
            confirmation = self.env['xas.tuerp.subscription.confirm.wizard'].create({
                'xas_option_id': self.id,
                'xas_pending_plan_name': checkout.get('pending_plan_name'),
                'xas_pending_created_at': checkout.get('pending_created_at'),
            })
            return {
                'type': 'ir.actions.act_window',
                'name': 'Confirmar nueva solicitud',
                'res_model': 'xas.tuerp.subscription.confirm.wizard',
                'res_id': confirmation.id,
                'view_mode': 'form',
                'views': [(False, 'form')],
                'target': 'new',
            }
        if not checkout or not checkout.get('checkout_url'):
            raise ValidationError('No fue posible iniciar Checkout Pro. Contacta a soporte.')
        return {'type': 'ir.actions.act_url', 'url': checkout['checkout_url'], 'target': 'self'}

    def action_purchase(self):
        """Crea el pago usando exclusivamente el plan central seleccionado."""
        return self._start_checkout()


class SubscriptionCancelWizard(models.TransientModel):
    _name = 'xas.tuerp.subscription.cancel.wizard'
    _description = 'Confirmar desactivación de renovación automática'

    def action_confirm(self):
        self.ensure_one()
        try:
            self.env['xas.user.connection']._admin_cancel_subscription(self.env.cr.dbname)
        except Exception as error:
            _logger.exception('No se pudo confirmar la cancelación de la renovación en %s.', self.env.cr.dbname)
            raise UserError(
                'No pudimos confirmar que la renovación se haya desactivado. '
                'Revisa su estado en Preferencias o contacta a soporte antes de intentar de nuevo.'
            ) from error
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'title': 'Renovación desactivada',
                'message': 'No se harán cargos futuros; tu plan conserva la vigencia pagada.',
                'type': 'success',
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            },
        }


class SubscriptionConfirmWizard(models.TransientModel):
    _name = 'xas.tuerp.subscription.confirm.wizard'
    _description = 'Confirmar reemplazo de suscripción pendiente'

    xas_option_id = fields.Many2one(
        'xas.tuerp.plan.update.option', required=True, readonly=True, ondelete='cascade',
    )
    xas_pending_plan_name = fields.Char(string='Plan pendiente', readonly=True)
    xas_pending_created_at = fields.Datetime(string='Solicitado el', readonly=True)

    def action_confirm(self):
        self.ensure_one()
        return self.xas_option_id._start_checkout(force_new_subscription=True)
