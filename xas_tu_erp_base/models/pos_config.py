# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

from odoo import api, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    @staticmethod
    def _xas_without_generic_card(methods):
        """Conserva las terminales y omite sólo la tarjeta genérica de Odoo."""
        return methods.filtered(
            lambda method: (method.name or '').strip().casefold() not in ('card', 'tarjeta')
            or bool(method.use_payment_terminal)
        )

    def _default_payment_methods(self):
        methods = super()._default_payment_methods()
        return self._xas_without_generic_card(methods)

    @api.model
    def _create_journal_and_payment_methods(self, cash_ref=None, cash_journal_vals=None):
        journal, method_ids = super()._create_journal_and_payment_methods(
            cash_ref=cash_ref,
            cash_journal_vals=cash_journal_vals,
        )
        methods = self.env['pos.payment.method'].browse(method_ids)
        return journal, self._xas_without_generic_card(methods).ids
