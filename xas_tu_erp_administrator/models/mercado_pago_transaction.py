# -*- coding: utf-8 -*-

import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import requests
from dateutil.relativedelta import relativedelta
from dateutil.parser import isoparse

from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import ValidationError
from odoo.modules.registry import Registry


_logger = logging.getLogger(__name__)
MERCADO_PAGO_API = 'https://api.mercadopago.com'


def _subscription_start_date():
    """Return an explicit UTC start so the first installment is due now."""
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


class TuErpMercadoPagoTransaction(models.Model):
    """Audita el pago de beneficios TU ERP gestionado mediante Checkout Pro."""

    _name = 'xas.tuerp.mercado.pago.transaction'
    _description = 'Pago TU ERP con Mercado Pago'
    _order = 'create_date desc'

    xas_instance_id = fields.Many2one(
        'xas.tuerp.customer.instance', string='Instancia', ondelete='set null', index=True,
        help=(
            'La referencia queda vacía si se elimina la instancia; '
            'la transacción se conserva como historial de pago.'
        ),
    )
    xas_plan_id = fields.Many2one(
        'xas.tuerp.subscription.plan', string='Plan', readonly=True, ondelete='restrict', index=True,
    )
    xas_payment_flow = fields.Selection(
        [('checkout', 'Pago individual'), ('subscription', 'Suscripción automática')],
        string='Modalidad', required=True, readonly=True, default='subscription', index=True,
    )
    xas_billing_period = fields.Selection(
        [('monthly', 'Mensual'), ('yearly', 'Anual')],
        string='Periodicidad contratada', required=True, readonly=True, default='monthly',
    )
    xas_billing_years = fields.Integer(
        string='Años contratados', required=True, readonly=True, default=1,
    )
    xas_preapproval_id = fields.Char(
        string='Suscripción Mercado Pago', readonly=True, copy=False, index=True,
    )
    xas_preapproval_status = fields.Char(string='Estado de suscripción', readonly=True)
    xas_preapproval_start_at = fields.Datetime(string='Inicio en Mercado Pago', readonly=True)
    xas_preapproval_end_at = fields.Datetime(string='Fin en Mercado Pago', readonly=True)
    xas_next_payment_at = fields.Datetime(string='Próximo cobro', readonly=True)
    xas_subscription_duration = fields.Char(
        string='Duración', compute='_compute_subscription_duration',
    )
    xas_authorized_payment_id = fields.Char(
        string='Última cuota Mercado Pago', readonly=True, copy=False, index=True,
    )
    xas_applied_installment_ids = fields.Json(string='Cuotas ya aplicadas', readonly=True, copy=False, default=list)
    xas_last_applied_installment_at = fields.Datetime(string='Fecha de la última cuota aplicada', readonly=True, copy=False)
    xas_authorized_payment_status = fields.Char(string='Estado de la última cuota', readonly=True)
    xas_external_reference = fields.Char(string='Referencia externa', required=True, readonly=True, index=True)
    xas_return_token = fields.Char(required=True, readonly=True, copy=False, groups='base.group_system')
    # Se conserva únicamente para compatibilidad con cobros anteriores; el plan
    # dinámico se identifica mediante xas_plan_id.
    xas_benefit_code = fields.Selection(
        [('remove_ads', 'Quitar anuncios')], string='Beneficio historico', readonly=True,
    )
    xas_amount = fields.Monetary(
        string='Importe',
        currency_field='xas_currency_id',
        required=True,
        readonly=True,
    )
    xas_currency_id = fields.Many2one('res.currency', string='Moneda', required=True, readonly=True)
    xas_status = fields.Selection(
        [
            ('draft', 'Borrador'),
            ('pending', 'Pendiente'),
            ('authorized', 'Autorizado'),
            ('in_process', 'En proceso'),
            ('in_mediation', 'En mediación'),
            ('approved', 'Aprobado'),
            ('rejected', 'Rechazado'),
            ('cancelled', 'Cancelado'),
            ('refunded', 'Reembolsado'),
            ('charged_back', 'Contracargo'),
            ('error', 'Error'),
        ],
        string='Estado', default='draft', required=True, readonly=True, index=True,
    )
    xas_status_detail = fields.Char(string='Detalle del estado', readonly=True)
    xas_preference_id = fields.Char(string='Preferencia', readonly=True, index=True)
    xas_payment_id = fields.Char(string='Pago', readonly=True, index=True)
    xas_checkout_url = fields.Char(string='URL de Checkout Pro', readonly=True)
    xas_requested_by_name = fields.Char(string='Solicitado por', readonly=True)
    xas_requested_by_login = fields.Char(string='Usuario solicitante', readonly=True)
    xas_requested_by_email = fields.Char(string='Correo del comprador', readonly=True)
    xas_payer_email = fields.Char(
        string='Correo enviado a Mercado Pago', readonly=True,
        help='En pruebas puede corresponder a la cuenta Comprador de sandbox.',
    )
    xas_approved_at = fields.Datetime(string='Aprobado el', readonly=True)
    xas_last_notification_at = fields.Datetime(string='Última notificación', readonly=True)

    _external_reference_unique = models.Constraint(
        'unique(xas_external_reference)', 'La referencia externa del pago debe ser única.',
    )
    _payment_id_unique = models.Constraint(
        'unique(xas_payment_id)', 'El identificador de Mercado Pago ya fue procesado.',
    )

    @api.depends('xas_payment_flow', 'xas_preapproval_end_at')
    def _compute_subscription_duration(self):
        for transaction in self:
            if transaction.xas_payment_flow != 'subscription':
                transaction.xas_subscription_duration = 'Periodo contratado'
            elif transaction.xas_preapproval_end_at:
                transaction.xas_subscription_duration = fields.Datetime.to_string(
                    transaction.xas_preapproval_end_at
                )
            else:
                transaction.xas_subscription_duration = 'Sin fecha de finalización'

    @api.model
    def _configuration(self):
        params = self.env['ir.config_parameter'].sudo()
        access_token = (params.get_param('xas_tu_erp_administrator.mp_access_token') or '').strip()
        public_url = (params.get_param('xas_tu_erp_administrator.mp_public_url') or '').strip().rstrip('/')
        if not access_token or not public_url:
            raise ValidationError(
                'Configura el Access Token y la URL pública de Mercado Pago en Administración TU ERP.'
            )
        if not public_url.startswith('https://'):
            raise ValidationError('La URL pública de Checkout Pro debe utilizar HTTPS.')
        return access_token, public_url

    @api.model
    def _api_request(self, method, path, payload=None, idempotency_key=None):
        access_token, _public_url = self._configuration()
        headers = {
            'Authorization': 'Bearer %s' % access_token,
            'Content-Type': 'application/json',
        }
        if idempotency_key:
            headers['X-Idempotency-Key'] = idempotency_key
        try:
            response = requests.request(
                method, '%s%s' % (MERCADO_PAGO_API, path), headers=headers,
                json=payload, timeout=20,
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as error:
            detail = getattr(error.response, 'text', '') if error.response is not None else str(error)
            _logger.exception('Falló una solicitud a Mercado Pago: %s', detail[:1000])
            raise ValidationError('Mercado Pago rechazó la solicitud. Detalle: %s' % detail[:500]) from error

    @staticmethod
    def _mercado_pago_datetime(value):
        """Convierte fechas ISO 8601 de Mercado Pago al UTC ingenuo de Odoo."""
        if not value:
            return False
        try:
            parsed = isoparse(value)
            if parsed.tzinfo:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
            return parsed
        except (TypeError, ValueError):
            _logger.warning('Mercado Pago devolvió una fecha no reconocida: %s', value)
            return False

    @api.model
    def _preference_checkout_url(self, preference):
        """APP_USR test sellers use the regular Checkout Pro redirect."""
        token, _public_url = self._configuration()
        sandbox = self.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.mp_use_sandbox', 'True',
        ) == 'True'
        if sandbox and token.startswith('APP_USR-'):
            seller = self._api_request('GET', '/users/me')
            if 'test_user' not in (seller.get('tags') or []):
                raise ValidationError('El modo de pruebas requiere un vendedor de prueba de Mercado Pago.')
            if str(preference.get('collector_id')) != str(seller.get('id')):
                raise ValidationError('La preferencia no corresponde al vendedor de prueba configurado.')
        elif (sandbox and not token.startswith('TEST-')) or (not sandbox and token.startswith('TEST-')):
            raise ValidationError('Las credenciales de Mercado Pago no corresponden al ambiente seleccionado.')
        legacy_sandbox = sandbox and token.startswith('TEST-')
        url = preference.get('sandbox_init_point' if legacy_sandbox else 'init_point')
        parsed = urlsplit(url or '')
        hosts = {'sandbox.mercadopago.com.mx'} if legacy_sandbox else {'www.mercadopago.com.mx', 'mercadopago.com.mx'}
        if parsed.scheme != 'https' or parsed.hostname not in hosts or parsed.username or parsed.password:
            raise ValidationError('Mercado Pago no devolvió una dirección de pago permitida.')
        return url

    @api.model
    def create_checkout(self, instance, values):
        payment_flow = (values.get('payment_flow') or 'checkout').strip()
        if payment_flow not in ('checkout', 'subscription'):
            raise ValidationError('La modalidad de pago solicitada no está disponible.')
        if payment_flow == 'subscription' and not values.get('recurring_authorized'):
            raise ValidationError(
                'Debes autorizar expresamente el cargo recurrente antes de crear la suscripción.'
            )
        plan_code = (values.get('plan_code') or values.get('benefit_code') or '').strip()
        billing_period = (values.get('billing_period') or 'monthly').strip()
        if billing_period not in ('monthly', 'yearly'):
            raise ValidationError('El periodo de pago solicitado no está disponible.')
        plan = self.env['xas.tuerp.subscription.plan'].sudo().search([
            ('xas_code', '=', plan_code), ('active', '=', True),
        ], limit=1)
        plan_price = plan._price_for_period(billing_period) if plan else 0
        if not plan or plan_price <= 0:
            raise ValidationError('El plan solicitado no esta disponible.')
        if instance.xas_plan_id and plan.xas_level <= instance.xas_plan_id.xas_level:
            raise ValidationError('Solo puedes seleccionar un plan superior al que ya tienes activo.')
        if instance.xas_plan_id == plan:
            raise ValidationError('Esta instancia ya tiene activo el plan seleccionado.')
        if plan.xas_currency_id.name != 'MXN':
            raise ValidationError('Checkout Pro solo admite por ahora planes configurados en MXN.')
        pending_subscriptions = self.search([
            ('xas_instance_id', '=', instance.id),
            ('xas_payment_flow', '=', 'subscription'),
            ('xas_status', 'in', ('pending', 'authorized', 'in_process')),
            ('xas_preapproval_status', 'not in', ('cancelled', 'canceled', 'paused')),
        ], order='create_date desc') if payment_flow == 'subscription' else self.browse()
        if pending_subscriptions and not values.get('force_new_subscription'):
            pending = pending_subscriptions[0]
            return {
                'confirmation_required': True,
                'pending_plan_name': pending.xas_plan_id.name,
                'pending_created_at': fields.Datetime.to_string(pending.create_date),
            }
        if pending_subscriptions:
            # A confirmed replacement must retire every unfinished recurring
            # authorization before creating another one, preventing both from
            # reaching their billing date independently.
            for pending in pending_subscriptions:
                if pending.xas_preapproval_id:
                    try:
                        pending._api_request(
                            'PUT', '/preapproval/%s' % pending.xas_preapproval_id,
                            payload={'status': 'canceled'},
                        )
                    except ValidationError as error:
                        raise ValidationError(
                            'No fue posible cancelar la solicitud recurrente anterior. '
                            'No se creó una nueva para evitar cargos duplicados.'
                        ) from error
                pending.write({
                    'xas_status': 'cancelled',
                    'xas_preapproval_status': 'cancelled',
                    'xas_status_detail': 'Reemplazada por una nueva solicitud confirmada.',
                })
        recent_pending = self.search([
            ('xas_instance_id', '=', instance.id),
            ('xas_plan_id', '=', plan.id),
            ('xas_status', '=', 'pending'),
            ('xas_payment_flow', '=', payment_flow),
            ('xas_amount', '=', plan_price),
            ('xas_billing_period', '=', billing_period),
            ('xas_billing_years', '=', 1),
            ('create_date', '>=', fields.Datetime.now() - timedelta(minutes=30)),
        ], order='create_date desc', limit=1)
        if recent_pending.xas_checkout_url:
            checkout_url = recent_pending.xas_checkout_url
            if payment_flow == 'checkout':
                # Refresh the provider's URL instead of reusing a legacy sandbox
                # redirect cached before this fix. Keep the same transaction.
                preference = self._api_request(
                    'GET', '/checkout/preferences/%s' % recent_pending.xas_preference_id,
                )
                checkout_url = self._preference_checkout_url(preference)
                recent_pending.write({'xas_checkout_url': checkout_url})
            if payment_flow == 'subscription' and self.env['ir.config_parameter'].sudo().get_param(
                'xas_tu_erp_administrator.mp_use_sandbox', 'True',
            ) == 'True':
                _access_token, public_url = self._configuration()
                checkout_url = '%s/tu-erp/subscription/card?%s' % (
                    public_url,
                    urlencode({'token': recent_pending.xas_return_token}),
                )
            result = {
                'transaction_id': recent_pending.id,
                'checkout_url': checkout_url,
            }
            if payment_flow == 'checkout':
                result['preference_id'] = recent_pending.xas_preference_id
            else:
                result['preapproval_id'] = recent_pending.xas_preapproval_id
            return result
        _access_token, public_url = self._configuration()
        requested_by_email = values.get('requested_by_email') or instance.xas_email
        payer_email = requested_by_email
        use_sandbox = self.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.mp_use_sandbox', 'True',
        ) == 'True'
        if payment_flow == 'subscription' and use_sandbox:
            payer_email = (
                self.env['ir.config_parameter'].sudo().get_param(
                    'xas_tu_erp_administrator.mp_test_payer_email',
                ) or ''
            ).strip()
            if not payer_email:
                raise ValidationError(
                    'Configura una cuenta Comprador de prueba para crear suscripciones en sandbox.'
                )
        external_reference = 'TUERP-PLAN-%s' % secrets.token_urlsafe(18)
        return_token = secrets.token_urlsafe(32)
        transaction = self.create({
            'xas_instance_id': instance.id,
            'xas_plan_id': plan.id,
            'xas_external_reference': external_reference,
            'xas_return_token': return_token,
            'xas_benefit_code': 'remove_ads' if plan.xas_code == 'remove_ads' else False,
            'xas_amount': plan_price,
            'xas_currency_id': plan.xas_currency_id.id,
            'xas_payment_flow': payment_flow,
            'xas_billing_period': billing_period,
            'xas_billing_years': 1,
            'xas_requested_by_name': values.get('requested_by_name'),
            'xas_requested_by_login': values.get('requested_by_login'),
            'xas_requested_by_email': requested_by_email,
            'xas_payer_email': payer_email,
        })
        common_query = urlencode({'db': self.env.cr.dbname, 'token': return_token})
        if payment_flow == 'checkout':
            webhook_query = urlencode({'db': self.env.cr.dbname, 'source_news': 'webhooks'})
            payload = {
                'items': [{
                    'id': plan.xas_code,
                    'title': 'TU ERP - %s' % plan.name,
                    'description': plan.xas_description or 'Plan para la instancia %s' % instance.xas_database_name,
                    'quantity': 1,
                    'currency_id': 'MXN',
                    'unit_price': float(plan_price),
                }],
                'payer': {'email': transaction.xas_payer_email},
                'external_reference': external_reference,
                'back_urls': {
                    status: '%s/tu-erp/checkout/%s?%s' % (public_url, status, common_query)
                    for status in ('success', 'pending', 'failure')
                },
                'notification_url': '%s/tu-erp/mercado-pago/webhook?%s' % (public_url, webhook_query),
                'auto_return': 'approved',
            }
            try:
                preference = self._api_request(
                    'POST', '/checkout/preferences', payload=payload,
                    idempotency_key=external_reference,
                )
            except ValidationError:
                transaction.write({'xas_status': 'error'})
                raise
            checkout_url = self._preference_checkout_url(preference)
            if not preference.get('id') or not checkout_url:
                transaction.write({'xas_status': 'error'})
                raise ValidationError('Mercado Pago no devolvió una preferencia válida.')
            transaction.write({
                'xas_preference_id': preference['id'],
                'xas_checkout_url': checkout_url,
                'xas_status': 'pending',
            })
            return {
                'transaction_id': transaction.id,
                'checkout_url': checkout_url,
                'preference_id': preference['id'],
            }

        recurring_months = 1
        if transaction.xas_billing_period == 'yearly':
            recurring_months = 12 * transaction.xas_billing_years
        payload = {
            'reason': 'TU ERP - %s' % plan.name,
            'external_reference': external_reference,
            'payer_email': transaction.xas_payer_email,
            'auto_recurring': {
                'frequency': recurring_months,
                'frequency_type': 'months',
                'start_date': _subscription_start_date(),
                'transaction_amount': float(plan_price),
                'currency_id': 'MXN',
            },
            'back_url': '%s/tu-erp/checkout/subscription?%s' % (public_url, common_query),
            'status': 'pending',
        }
        if use_sandbox:
            checkout_url = '%s/tu-erp/subscription/card?%s' % (
                public_url, urlencode({'token': return_token}),
            )
            transaction.write({
                'xas_checkout_url': checkout_url,
                'xas_status': 'pending',
                'xas_preapproval_status': 'pending',
            })
            return {
                'transaction_id': transaction.id,
                'checkout_url': checkout_url,
            }
        try:
            preapproval = self._api_request(
                'POST', '/preapproval', payload=payload,
                idempotency_key=external_reference,
            )
        except ValidationError:
            transaction.write({'xas_status': 'error'})
            raise
        checkout_url = preapproval.get('init_point')
        if not preapproval.get('id') or not checkout_url:
            transaction.write({'xas_status': 'error'})
            raise ValidationError('Mercado Pago no devolvió una suscripción válida.')
        transaction.write({
            'xas_preapproval_id': preapproval['id'],
            'xas_preapproval_status': preapproval.get('status'),
            'xas_checkout_url': checkout_url,
            'xas_status': 'pending',
        })
        return {
            'transaction_id': transaction.id,
            'checkout_url': checkout_url,
            'preapproval_id': preapproval['id'],
        }

    def authorize_sandbox_subscription(self, card_token_id):
        """Autoriza una suscripción de prueba sin almacenar datos de tarjeta."""
        self.ensure_one()
        if self.xas_payment_flow != 'subscription':
            raise ValidationError('La transacción no corresponde a una suscripción.')
        if self.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.mp_use_sandbox', 'True',
        ) != 'True':
            raise ValidationError('El formulario de prueba no está habilitado en producción.')
        card_token_id = (card_token_id or '').strip()
        if not card_token_id or len(card_token_id) > 160:
            raise ValidationError('Mercado Pago no devolvió un token de tarjeta válido.')

        recurring_months = 1
        if self.xas_billing_period == 'yearly':
            recurring_months = 12 * (self.xas_billing_years or 1)
        payload = {
            'reason': 'TU ERP - %s' % self.xas_plan_id.name,
            'external_reference': self.xas_external_reference,
            'payer_email': self.xas_payer_email,
            'card_token_id': card_token_id,
            'auto_recurring': {
                'frequency': recurring_months,
                'frequency_type': 'months',
                'start_date': _subscription_start_date(),
                'transaction_amount': float(self.xas_amount),
                'currency_id': 'MXN',
            },
            'back_url': '%s/tu-erp/checkout/subscription?%s' % (
                self._configuration()[1],
                urlencode({'db': self.env.cr.dbname, 'token': self.xas_return_token}),
            ),
            'status': 'authorized',
        }
        try:
            # Una preaprobación pendiente creada mediante el checkout alojado no
            # puede ser autorizada por el vendedor. El token del pagador debe
            # originar una autorización nueva.
            preapproval = self._api_request(
                'POST', '/preapproval', payload=payload,
                idempotency_key='%s-card' % self.xas_external_reference,
            )
        except ValidationError as error:
            self.write({
                'xas_status': 'error',
                'xas_status_detail': str(error)[:500],
            })
            raise
        if not preapproval.get('id'):
            self.write({'xas_status': 'error'})
            raise ValidationError('Mercado Pago no devolvió una suscripción válida.')
        self.write({
            'xas_preapproval_id': preapproval['id'],
            'xas_preapproval_status': preapproval.get('status') or 'authorized',
            'xas_preapproval_start_at': self._mercado_pago_datetime(
                (preapproval.get('auto_recurring') or {}).get('start_date')
            ),
            'xas_preapproval_end_at': self._mercado_pago_datetime(
                (preapproval.get('auto_recurring') or {}).get('end_date')
            ),
            'xas_next_payment_at': self._mercado_pago_datetime(preapproval.get('next_payment_date')),
            'xas_status': 'authorized',
            'xas_status_detail': False,
        })
        # La primera cuota suele estar disponible en cuanto se autoriza la
        # tarjeta. Conciliarla aquí evita que el usuario espere al siguiente
        # ciclo del cron para ver aplicado su plan.
        try:
            self.action_reconcile_subscription()
        except ValidationError:
            # La autorización ya existe. Si la cuota todavía no está disponible
            # o la consulta falla temporalmente, el webhook o el cron la retomará.
            _logger.exception(
                'La suscripción %s quedó autorizada, pero su primera cuota aún no se concilió.',
                self.xas_preapproval_id,
            )
        return True

    def process_preapproval(self):
        """Consulta y registra el estado vigente de la autorización recurrente."""
        self.ensure_one()
        if not self.xas_preapproval_id:
            return False
        preapproval = self._api_request('GET', '/preapproval/%s' % self.xas_preapproval_id)
        if preapproval.get('external_reference') != self.xas_external_reference:
            raise ValidationError('La referencia de la suscripción no coincide.')
        was_canceled = self.xas_preapproval_status in ('canceled', 'cancelled')
        status = preapproval.get('status') or 'pending'
        if was_canceled and status == 'authorized':
            raise ValidationError(
                'Mercado Pago devolvió una suscripción autorizada tras su cancelación; '
                'se requiere revisar la conciliación antes de reactivar cargos.'
            )
        auto_recurring = preapproval.get('auto_recurring') or {}
        self.write({
            'xas_preapproval_status': status,
            'xas_preapproval_start_at': self._mercado_pago_datetime(auto_recurring.get('start_date')),
            'xas_preapproval_end_at': self._mercado_pago_datetime(auto_recurring.get('end_date')),
            'xas_next_payment_at': self._mercado_pago_datetime(preapproval.get('next_payment_date')),
            'xas_last_notification_at': fields.Datetime.now(),
        })
        instance = self.xas_instance_id.sudo()
        # Una notificación tardía de una suscripción anterior no debe apagar
        # la renovación de la suscripción vigente.
        if instance.xas_mp_preapproval_id == self.xas_preapproval_id:
            instance.write({
                'xas_mp_preapproval_id': self.xas_preapproval_id if status == 'authorized' else False,
                'xas_auto_renew': status == 'authorized',
            })
        elif (not instance.xas_mp_preapproval_id and status == 'authorized'
              and not was_canceled and self.xas_status != 'cancelled'):
            instance.write({
                'xas_mp_preapproval_id': self.xas_preapproval_id,
                'xas_auto_renew': True,
            })
        return status

    @api.model
    def reconcile_preapproval(self, preapproval_id):
        """Localiza una suscripción notificada por Mercado Pago."""
        transaction = self.search([('xas_preapproval_id', '=', str(preapproval_id))], limit=1)
        return transaction.process_preapproval() if transaction else False

    @api.model
    def reconcile_authorized_payment(self, authorized_payment_id):
        """Procesa una cuota notificada por el motor de suscripciones."""
        invoice = self._api_request(
            'GET', '/authorized_payments/%s' % str(authorized_payment_id),
        )
        transaction = self.search([
            ('xas_preapproval_id', '=', str(invoice.get('preapproval_id') or '')),
        ], limit=1)
        if not transaction:
            _logger.warning(
                'La cuota recurrente %s pertenece a una suscripción desconocida.',
                authorized_payment_id,
            )
            return False
        return transaction._process_authorized_payment_data(invoice)

    def _process_authorized_payment_data(self, invoice):
        self.ensure_one()
        if str(invoice.get('preapproval_id') or '') != self.xas_preapproval_id:
            raise ValidationError('La suscripción de la cuota no coincide.')
        if str(invoice.get('external_reference') or '') != self.xas_external_reference:
            raise ValidationError('La referencia externa de la cuota no coincide.')
        if invoice.get('currency_id') != self.xas_currency_id.name:
            raise ValidationError('La moneda de la cuota no coincide.')
        if Decimal(str(invoice.get('transaction_amount', 0))) != Decimal(str(self.xas_amount)):
            raise ValidationError('El importe de la cuota no coincide.')
        authorized_payment_id = str(invoice.get('id') or '')
        payment = invoice.get('payment') or {}
        payment_status = payment.get('status') or invoice.get('summarized') or invoice.get('status')
        payment_id = str(payment.get('id') or '')
        installment_at = self._mercado_pago_datetime(invoice.get('debit_date') or invoice.get('date_created'))
        if not authorized_payment_id or not installment_at:
            raise ValidationError('La cuota no incluye un identificador y una fecha válidos; no se modifica la vigencia.')
        # Bootstrap legacy records from the provider's last known approved installment.
        # Fetch before locking; repeated historical notifications must never re-grant time.
        legacy_at = False
        legacy_id = self.xas_authorized_payment_id if self.xas_status == 'approved' and not self.xas_last_applied_installment_at else False
        if legacy_id:
            legacy = invoice if legacy_id == authorized_payment_id else self._api_request('GET', '/authorized_payments/%s' % legacy_id)
            if str(legacy.get('id') or '') != legacy_id or str(legacy.get('preapproval_id') or '') != self.xas_preapproval_id or str(legacy.get('external_reference') or '') != self.xas_external_reference:
                raise ValidationError('No se pudo verificar la cuota previamente aplicada; no se modifica la vigencia.')
            legacy_at = self._mercado_pago_datetime(legacy.get('debit_date') or legacy.get('date_created'))
            if not legacy_at:
                raise ValidationError('La cuota previamente aplicada no tiene una fecha válida.')
        self.process_preapproval()
        self.env.cr.execute('UPDATE xas_tuerp_mercado_pago_transaction SET write_date=NOW() WHERE id=%s', [self.id])
        self.invalidate_recordset()
        if payment_status == 'approved':
            self._record_paid_period(invoice)
        applied = list(self.xas_applied_installment_ids or [])
        if legacy_at and not self.xas_last_applied_installment_at:
            self.write({'xas_last_applied_installment_at': legacy_at,
                        'xas_applied_installment_ids': list(dict.fromkeys(applied + [legacy_id]))})
            applied = list(self.xas_applied_installment_ids)
        if authorized_payment_id in applied or (self.xas_last_applied_installment_at and installment_at <= self.xas_last_applied_installment_at):
            return payment_status
        values = {
            'xas_authorized_payment_id': authorized_payment_id or False,
            'xas_authorized_payment_status': payment_status,
            'xas_status_detail': payment.get('status_detail') or payment_status,
            'xas_last_notification_at': fields.Datetime.now(),
        }
        if payment_status in dict(self._fields['xas_status'].selection):
            values['xas_status'] = payment_status
        elif payment_status in ('pending', 'scheduled'):
            values['xas_status'] = 'pending'
        if payment_id:
            values['xas_payment_id'] = payment_id
        if payment_status == 'approved':
            values.update({
                'xas_status': 'approved',
                'xas_approved_at': self._mercado_pago_datetime(payment.get('date_approved')) or installment_at,
                'xas_last_applied_installment_at': installment_at,
                'xas_applied_installment_ids': applied + [authorized_payment_id],
            })
        self.write(values)
        if payment_status == 'approved':
            self._grant_benefit()
        return payment_status

    def action_reconcile_subscription(self):
        """Consulta manualmente la suscripción y sus cuotas recientes."""
        for transaction in self.filtered('xas_preapproval_id'):
            transaction.process_preapproval()
            result = transaction._api_request(
                'GET', '/authorized_payments/search?%s' % urlencode({
                    'preapproval_id': transaction.xas_preapproval_id,
                }),
            )
            invoices = sorted(
                result.get('results') or [], key=lambda item: item.get('date_created') or '',
            )
            for invoice in invoices:
                transaction._process_authorized_payment_data(invoice)
        return True

    @api.model
    def _cron_reconcile_subscriptions(self):
        transactions = self.search([
            ('xas_payment_flow', '=', 'subscription'),
            ('xas_preapproval_id', '!=', False),
            ('xas_preapproval_status', 'in', ('authorized', 'pending')),
        ], limit=100)
        for transaction in transactions:
            try:
                transaction.action_reconcile_subscription()
            except Exception:
                _logger.exception('No fue posible conciliar la suscripción %s.', transaction.id)

    def process_payment(self, payment_id):
        """Consulta la fuente oficial y aplica el beneficio de forma idempotente."""
        self.ensure_one()
        payment = self._api_request('GET', '/v1/payments/%s' % payment_id)
        return self._process_payment_data(payment_id, payment)

    @api.model
    def reconcile_payment(self, payment_id):
        """Localiza la operación mediante la referencia devuelta por la API oficial."""
        payment = self._api_request('GET', '/v1/payments/%s' % payment_id)
        external_reference = payment.get('external_reference')
        transaction = self.search([
            ('xas_external_reference', '=', external_reference),
        ], limit=1)
        if not transaction:
            _logger.warning(
                'El pago Mercado Pago %s usa una referencia externa desconocida.', payment_id,
            )
            return False
        return transaction._process_payment_data(payment_id, payment)

    def _process_payment_data(self, payment_id, payment):
        self.ensure_one()
        if payment.get('external_reference') != self.xas_external_reference:
            raise ValidationError('La referencia externa del pago no coincide.')
        if payment.get('currency_id') != self.xas_currency_id.name:
            raise ValidationError('La moneda del pago no coincide.')
        if Decimal(str(payment.get('transaction_amount', 0))) != Decimal(str(self.xas_amount)):
            raise ValidationError('El importe del pago no coincide.')
        status = payment.get('status') or 'error'
        known_status = status if status in dict(self._fields['xas_status'].selection) else 'error'
        payment_id = str(payment_id)
        already_applied = self.xas_status == 'approved' and self.xas_payment_id == payment_id
        values = {
            'xas_payment_id': payment_id,
            'xas_status': known_status,
            'xas_status_detail': payment.get('status_detail'),
            'xas_last_notification_at': fields.Datetime.now(),
        }
        if status == 'approved' and self.xas_status != 'approved':
            values['xas_approved_at'] = fields.Datetime.now()
        self.write(values)
        if status == 'approved':
            self._record_paid_period(payment, recurring=False)
        if status == 'approved' and not already_applied:
            self._grant_benefit()
        elif status in ('refunded', 'charged_back', 'cancelled'):
            self._revoke_benefit()
        return status

    def _grant_benefit(self):
        """Marca el derecho central y lo replica en la base cliente."""
        self.ensure_one()
        if not self.xas_plan_id:
            return False
        approved_at = self.xas_approved_at or fields.Datetime.now()
        previous_preapproval_id = self.xas_instance_id.xas_mp_preapproval_id
        start_date = (self.xas_last_applied_installment_at or approved_at).replace(tzinfo=timezone.utc).astimezone(ZoneInfo('America/Mexico_City')).date() if self.xas_payment_flow == 'subscription' else fields.Date.context_today(self)
        if self.xas_billing_period == 'yearly':
            subscription_end = start_date + relativedelta(years=self.xas_billing_years)
        else:
            subscription_end = start_date + relativedelta(months=1)
        instance_values = {
            'xas_plan_id': self.xas_plan_id.id,
            'xas_subscription_state': 'active',
            'xas_subscription_start': start_date,
            'xas_subscription_end': subscription_end,
            'xas_contracted_billing_period': self.xas_billing_period,
            'xas_auto_renew': (
                self.xas_payment_flow == 'subscription'
                and self.xas_preapproval_status == 'authorized'
            ),
            'xas_mp_preapproval_id': (
                self.xas_preapproval_id
                if self.xas_preapproval_status == 'authorized' else False
            ),
            'xas_previous_plan_id': False,
            'xas_renewal_required': False,
        }
        if self.xas_plan_id.xas_code == 'remove_ads':
            instance_values.update({'xas_ads_removed': True, 'xas_ads_removed_at': approved_at})
        self.xas_instance_id.sudo().write(instance_values)
        if (
            previous_preapproval_id
            and self.xas_preapproval_id
            and previous_preapproval_id != self.xas_preapproval_id
        ):
            try:
                self._api_request(
                    'PUT', '/preapproval/%s' % previous_preapproval_id,
                    payload={'status': 'canceled'},
                )
            except ValidationError:
                _logger.exception(
                    'El nuevo plan fue activado, pero no se pudo cancelar la suscripción anterior %s.',
                    previous_preapproval_id,
                )
        database_name = self.xas_instance_id.xas_database_name
        try:
            with Registry(database_name).cursor() as cursor:
                target_env = api.Environment(cursor, SUPERUSER_ID, {})
                params = target_env['ir.config_parameter'].sudo()
                params.set_param('xas_tu_erp_base.ads_removed', True)
                params.set_param('xas_tu_erp_base.ads_removed_at', fields.Datetime.to_string(approved_at))
                params.set_param('xas_tu_erp_base.plan_code', self.xas_plan_id.xas_code)
                params.set_param('xas_tu_erp_base.plan_name', self.xas_plan_id.name)
                params.set_param(
                    'xas_tu_erp_base.subscription_end',
                    fields.Date.to_string(instance_values['xas_subscription_end']),
                )
                params.set_param('xas_tu_erp_base.renewal_required', False)
                cursor.commit()
        except Exception:
            _logger.exception('El pago %s fue aprobado, pero no se sincronizó la base %s.', self.id, database_name)
            raise
        return True

    def _revoke_benefit(self):
        """Revoca el derecho si ya no existe otro pago aprobado para la instancia."""
        self.ensure_one()
        another_approved = self.search_count([
            ('id', '!=', self.id),
            ('xas_instance_id', '=', self.xas_instance_id.id),
            ('xas_plan_id', '=', self.xas_plan_id.id),
            ('xas_status', '=', 'approved'),
        ])
        if another_approved:
            return False
        trial_plan = self.env.ref('xas_tu_erp_administrator.subscription_plan_trial', raise_if_not_found=False)
        self.xas_instance_id.sudo().write({
            'xas_plan_id': trial_plan.id if trial_plan else False,
            'xas_subscription_state': 'trial' if trial_plan else 'cancelled',
            'xas_ads_removed': False,
            'xas_ads_removed_at': False,
            'xas_subscription_start': False,
            'xas_subscription_end': False,
            'xas_auto_renew': False,
            'xas_mp_preapproval_id': False,
        })
        database_name = self.xas_instance_id.xas_database_name
        with Registry(database_name).cursor() as cursor:
            target_env = api.Environment(cursor, SUPERUSER_ID, {})
            params = target_env['ir.config_parameter'].sudo()
            params.set_param('xas_tu_erp_base.ads_removed', False)
            params.set_param('xas_tu_erp_base.ads_removed_at', '')
            params.set_param('xas_tu_erp_base.plan_code', trial_plan.xas_code if trial_plan else '')
            params.set_param('xas_tu_erp_base.plan_name', trial_plan.name if trial_plan else 'Sin plan')
            cursor.commit()
        return True
