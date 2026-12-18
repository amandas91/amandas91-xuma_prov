# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
from odoo import _, models
from odoo.exceptions import UserError


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    def _open_tu_erp_mercado_pago_method(self, terminal_type):
        self.ensure_one()
        company = self.pos_config_id.company_id or self.env.company
        self.env['pos.payment.method']._ensure_mercado_pago_methods()
        payment_method = self.env['pos.payment.method'].search([
            ('company_id', '=', company.id),
            ('use_payment_terminal', '=', terminal_type),
        ], limit=1)
        if not payment_method:
            raise UserError(_("No fue posible preparar el método de pago para esta empresa."))
        return {
            'type': 'ir.actions.act_window',
            'name': payment_method.name,
            'res_model': 'pos.payment.method',
            'res_id': payment_method.id,
            'views': [(
                self.env.ref(
                    'xas_tu_erp_base.pos_payment_method_view_form_mercado_pago'
                ).id,
                'form',
            )],
            'target': 'current',
        }

    def action_open_mercado_pago_smart(self):
        return self._open_tu_erp_mercado_pago_method('mercado_pago_smart')

    def action_open_mercado_pago_tap(self):
        return self._open_tu_erp_mercado_pago_method('mercado_pago_tap')
