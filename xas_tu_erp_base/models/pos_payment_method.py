# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
import logging
import re
import uuid

import requests

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


_logger = logging.getLogger(__name__)

MERCADO_PAGO_API_URL = "https://api.mercadopago.com"
MERCADO_PAGO_TIMEOUT = 20


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    mercado_pago_access_token = fields.Char(
        string="Access Token de Mercado Pago",
        copy=False,
        groups="point_of_sale.group_pos_manager",
        help="Credencial privada de la cuenta de Mercado Pago del comercio.",
    )
    mercado_pago_terminal_id = fields.Char(
        string="Terminal Point Smart",
        copy=False,
        help="Identificador de la terminal configurada en modo PDV.",
    )
    mercado_pago_description = fields.Char(
        string="Descripción del cobro",
        default="Venta en TU ERP",
        help="Descripción general que se enviará a Mercado Pago.",
    )
    mercado_pago_receipt_email = fields.Char(
        string="Correo de respaldo para comprobantes",
        help="Se usa cuando la venta no tiene un cliente con correo.",
    )
    mercado_pago_tap_instructions = fields.Text(
        string="Instrucciones de Point Tap",
        default=(
            "Abre la aplicación de Mercado Pago en el teléfono, entra a Cobrar > "
            "Point Tap y realiza el cobro por el importe mostrado."
        ),
    )

    def _get_payment_terminal_selection(self):
        return super()._get_payment_terminal_selection() + [
            ('mercado_pago_smart', 'Mercado Pago Point Smart'),
            ('mercado_pago_tap', 'Mercado Pago Point Tap'),
        ]

    @api.model
    def _load_pos_data_fields(self, config):
        values = super()._load_pos_data_fields(config)
        return values + [
            'mercado_pago_description',
            'mercado_pago_tap_instructions',
            'mercado_pago_receipt_email',
        ]

    @api.model
    def _ensure_mercado_pago_methods(self):
        """Crea ambos métodos y los agrega a todos los POS de su compañía."""
        methods_by_company = {}
        companies = self.env['res.company'].sudo().search([])
        for company in companies:
            bank_journal = self.env['account.journal'].sudo().search([
                ('company_id', '=', company.id),
                ('type', '=', 'bank'),
            ], limit=1)
            company_methods = self.browse()
            for terminal_type, name in (
                ('mercado_pago_smart', 'Mercado Pago Point Smart'),
                ('mercado_pago_tap', 'Mercado Pago Point Tap'),
            ):
                payment_method = self.sudo().search([
                    ('company_id', '=', company.id),
                    ('use_payment_terminal', '=', terminal_type),
                ], limit=1)
                if not payment_method:
                    payment_method = self.sudo().create({
                        'name': name,
                        'company_id': company.id,
                        'journal_id': bank_journal.id or False,
                        'payment_method_type': 'terminal',
                        'use_payment_terminal': terminal_type,
                    })
                company_methods |= payment_method
            methods_by_company[company.id] = company_methods

        configs = self.env['pos.config'].sudo().search([])
        for config in configs:
            missing_methods = methods_by_company.get(config.company_id.id, self.browse()) - config.payment_method_ids
            if missing_methods:
                config.with_context(bypass_payment_method_ids_forbidden_change=True).write({
                    'payment_method_ids': [fields.Command.link(method.id) for method in missing_methods],
                })
        return self.search([('use_payment_terminal', 'in', ('mercado_pago_smart', 'mercado_pago_tap'))])

    def _check_mercado_pago_pos_access(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("No tienes permisos para procesar pagos del Punto de Venta."))

    def _mercado_pago_request(self, method, endpoint, payload=None, idempotency_key=None):
        self.ensure_one()
        self._check_mercado_pago_pos_access()
        token = self.sudo().mercado_pago_access_token
        if not token:
            raise UserError(_("Configura el Access Token de Mercado Pago en el método de pago."))
        headers = {'Authorization': f'Bearer {token}'}
        if idempotency_key:
            headers['X-Idempotency-Key'] = idempotency_key
        try:
            response = requests.request(
                method,
                f'{MERCADO_PAGO_API_URL}{endpoint}',
                headers=headers,
                json=payload,
                timeout=MERCADO_PAGO_TIMEOUT,
            )
            response_data = response.json() if response.content else {}
        except (requests.RequestException, ValueError) as error:
            _logger.exception("Mercado Pago Point request failed")
            raise UserError(_("No fue posible comunicarse con Mercado Pago: %s", error)) from error
        if not response.ok:
            message = response_data.get('message') or response_data.get('error') or response.text
            raise UserError(_("Mercado Pago rechazó la solicitud: %s", message))
        return response_data

    def mercado_pago_smart_create_order(self, amount, reference):
        self.ensure_one()
        if self.use_payment_terminal != 'mercado_pago_smart':
            raise UserError(_("El método seleccionado no es Point Smart."))
        if not self.mercado_pago_terminal_id:
            raise UserError(_("Configura la terminal Point Smart antes de cobrar."))
        if amount <= 0:
            raise UserError(_("El importe debe ser mayor que cero."))
        clean_reference = re.sub(r'[^A-Za-z0-9_-]', '', reference or '')[:64]
        if not clean_reference:
            clean_reference = uuid.uuid4().hex
        payload = {
            'type': 'point',
            'external_reference': clean_reference,
            'expiration_time': 'PT10M',
            'transactions': {'payments': [{'amount': f'{amount:.2f}'}]},
            'config': {
                'point': {
                    'terminal_id': self.mercado_pago_terminal_id,
                    'print_on_terminal': 'seller_ticket',
                },
            },
            'description': self.mercado_pago_description or _("Venta en TU ERP"),
        }
        result = self._mercado_pago_request(
            'POST', '/v1/orders', payload, idempotency_key=clean_reference
        )
        return self._mercado_pago_normalize_order(result)

    def mercado_pago_smart_get_order(self, order_id):
        self.ensure_one()
        if not re.fullmatch(r'[A-Za-z0-9_-]+', order_id or ''):
            raise UserError(_("La referencia de Mercado Pago no es válida."))
        result = self._mercado_pago_request('GET', f'/v1/orders/{order_id}')
        return self._mercado_pago_normalize_order(result)

    def mercado_pago_smart_cancel_order(self, order_id):
        self.ensure_one()
        if not order_id:
            return {'cancelled': True}
        if not re.fullmatch(r'[A-Za-z0-9_-]+', order_id):
            raise UserError(_("La referencia de Mercado Pago no es válida."))
        self._mercado_pago_request('POST', f'/v1/orders/{order_id}/cancel')
        return {'cancelled': True}

    @api.model
    def _mercado_pago_normalize_order(self, result):
        payments = (result.get('transactions') or {}).get('payments') or []
        payment = payments[0] if payments else {}
        status = payment.get('status') or result.get('status') or 'pending'
        status_detail = payment.get('status_detail') or result.get('status_detail') or ''
        return {
            'id': result.get('id'),
            'status': status,
            'status_detail': status_detail,
            'approved': status in ('approved', 'processed'),
            'failed': status in ('rejected', 'cancelled', 'expired', 'failed'),
            'payment_id': payment.get('id'),
        }

    @api.model
    def _disable_customer_account_method(self):
        methods = self.search([
            ('name', 'ilike', 'Cuenta de cliente'),
        ])
        if methods:
            methods.write({'active': False})
