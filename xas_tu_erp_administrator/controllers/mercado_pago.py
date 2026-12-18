# -*- coding: utf-8 -*-

import hashlib
import hmac
import html as html_lib
import logging
from urllib.parse import urlencode

from werkzeug.wrappers import Response

from odoo import http
from odoo.http import request
from odoo.exceptions import ValidationError


_logger = logging.getLogger(__name__)


class TuErpMercadoPagoController(http.Controller):

    @staticmethod
    def _subscription_transaction(token):
        return request.env['xas.tuerp.mercado.pago.transaction'].sudo().search([
            ('xas_return_token', '=', token or ''),
            ('xas_payment_flow', '=', 'subscription'),
        ], limit=1)

    @staticmethod
    def _lock_subscription_transaction(transaction):
        # Evita que autorizar y cancelar desde dos pestañas cambie el mismo pago a la vez.
        request.env.cr.execute(
            'SELECT id FROM xas_tuerp_mercado_pago_transaction WHERE id = %s FOR UPDATE',
            (transaction.id,),
        )
        transaction.invalidate_recordset([
            'xas_status', 'xas_preapproval_status', 'xas_preapproval_id',
        ])

    @staticmethod
    def _safe_access_url(transaction):
        access_url = (transaction.xas_instance_id.xas_access_url or '/web').strip()
        if access_url.startswith('//') or not (
            access_url.startswith('https://') or access_url.startswith('/')
        ):
            return '/web'
        return access_url

    @staticmethod
    def _card_error_feedback(detail):
        detail = (detail or '').lower()
        if any(code in detail for code in ('security_code', 'secu', 'cvv')):
            return 'securityCode', 'El código de seguridad no es válido.'
        if any(code in detail for code in ('expiration', 'expi', 'bad_filled_date')):
            return 'expirationDate', 'La fecha de vencimiento no es válida o la tarjeta ya venció.'
        if any(code in detail for code in ('cardholder', 'holder')):
            return 'cardholderName', 'El nombre del titular no es válido.'
        return 'cardNumber', 'La tarjeta no es válida. Revisa el número y vuelve a intentarlo.'

    @http.route(
        '/tu-erp/subscription/card', type='http', auth='public',
        methods=['GET'], csrf=False, save_session=False,
    )
    def subscription_card(self, token=None, **kwargs):
        transaction = self._subscription_transaction(token)
        if not transaction:
            return Response('La solicitud de suscripción no es válida.', status=404)
        if transaction.xas_status == 'cancelled':
            return request.redirect(self._safe_access_url(transaction), code=303, local=False)
        if transaction.xas_status not in ('pending', 'error') or transaction.xas_preapproval_id:
            return request.redirect('/tu-erp/subscription/card/result?%s' % urlencode({
                'token': transaction.xas_return_token,
            }), code=303)
        public_key = (
            request.env['ir.config_parameter'].sudo().get_param(
                'xas_tu_erp_administrator.mp_public_key',
            ) or ''
        ).strip()
        if not public_key:
            return Response(
                'Falta configurar la Public Key de Mercado Pago en Administración TU ERP.',
                status=503,
            )
        initial_error_field = False
        initial_error_message = False
        if kwargs.get('invalid') == '1' and transaction.xas_status_detail:
            initial_error_field, initial_error_message = self._card_error_feedback(
                transaction.xas_status_detail
            )
        return request.render('xas_tu_erp_administrator.subscription_card_form', {
            'transaction': transaction,
            'public_key': public_key,
            'token': token,
            'initial_error_field': initial_error_field,
            'initial_error_message': initial_error_message,
        })

    @http.route(
        '/tu-erp/subscription/card/authorize', type='http', auth='public',
        methods=['POST'], csrf=False, save_session=False,
    )
    def subscription_card_authorize(self, token=None, card_token_id=None, **kwargs):
        transaction = self._subscription_transaction(token)
        if not transaction:
            return Response('La solicitud de suscripción no es válida.', status=404)
        self._lock_subscription_transaction(transaction)
        if transaction.xas_status == 'cancelled':
            return request.redirect(self._safe_access_url(transaction), code=303, local=False)
        if transaction.xas_status not in ('pending', 'error') or transaction.xas_preapproval_id:
            return request.redirect('/tu-erp/subscription/card/result?%s' % urlencode({
                'token': transaction.xas_return_token,
            }), code=303)
        try:
            transaction.authorize_sandbox_subscription(card_token_id)
        except ValidationError as error:
            transaction.sudo().write({'xas_status_detail': str(error)[:500]})
            return request.redirect('/tu-erp/subscription/card?%s' % urlencode({
                'token': transaction.xas_return_token,
                'invalid': '1',
            }), code=303)
        return request.redirect('/tu-erp/subscription/card/result?%s' % urlencode({
            'token': transaction.xas_return_token,
        }), code=303)

    @http.route(
        '/tu-erp/subscription/card/cancel', type='http', auth='public',
        methods=['POST'], csrf=False, save_session=False,
    )
    def subscription_card_cancel(self, token=None, **kwargs):
        transaction = self._subscription_transaction(token)
        if not transaction:
            return Response('La solicitud de suscripción no es válida.', status=404)
        self._lock_subscription_transaction(transaction)
        if transaction.xas_status in ('pending', 'error') and not transaction.xas_preapproval_id:
            transaction.write({
                'xas_status': 'cancelled',
                'xas_preapproval_status': 'cancelled',
                'xas_status_detail': 'El cliente canceló antes de autorizar el cargo.',
            })
        return request.redirect(self._safe_access_url(transaction), code=303, local=False)

    @http.route(
        '/tu-erp/subscription/card/result', type='http', auth='public',
        methods=['GET'], csrf=False, save_session=False,
    )
    def subscription_card_result(self, token=None, **kwargs):
        transaction = self._subscription_transaction(token)
        if not transaction:
            return Response('La solicitud de suscripción no es válida.', status=404)
        success = transaction.xas_preapproval_status == 'authorized'
        technical_message = transaction.xas_status_detail or ''
        if success:
            message = (
                'La solicitud fue registrada correctamente. En cuanto se confirme el pago, '
                'podrás contar con los beneficios de tu plan.'
            )
        elif 'CC_VAL_433' in technical_message:
            message = (
                'No pudimos validar la tarjeta de prueba. '
                'Para simular una aprobación, escribe APRO como nombre del titular '
                'y verifica el número, vencimiento, código de seguridad e identificación.'
            )
        else:
            message = (
                'No pudimos autorizar la suscripción. '
                'Revisa los datos e inténtalo nuevamente.'
            )
        return request.render('xas_tu_erp_administrator.subscription_card_result', {
            'success': success,
            'message': message,
            'technical_message': technical_message if not success else '',
            'retry_url': '/tu-erp/subscription/card?%s' % urlencode({
                'token': transaction.xas_return_token,
            }),
            'access_url': self._safe_access_url(transaction),
        })

    @staticmethod
    def _valid_signature(data_id):
        params = request.env['ir.config_parameter'].sudo()
        secret = (params.get_param('xas_tu_erp_administrator.mp_webhook_secret') or '').strip()
        signature = request.httprequest.headers.get('x-signature', '')
        request_id = request.httprequest.headers.get('x-request-id', '')
        parts = dict(
            (key.strip(), value.strip())
            for item in signature.split(',') if '=' in item
            for key, value in [item.split('=', 1)]
        )
        timestamp = parts.get('ts')
        received_hash = parts.get('v1')
        if not all((secret, data_id, request_id, timestamp, received_hash)):
            return False
        manifest = 'id:%s;request-id:%s;ts:%s;' % (str(data_id).lower(), request_id, timestamp)
        expected_hash = hmac.new(
            secret.encode(), manifest.encode(), hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected_hash, received_hash)

    @http.route(
        '/tu-erp/mercado-pago/webhook', type='http', auth='public',
        methods=['POST'], csrf=False, save_session=False,
    )
    def mercado_pago_webhook(self, **kwargs):
        try:
            payload = request.get_json_data() or {}
        except (TypeError, ValueError):
            payload = {}
        data_id = (
            request.httprequest.args.get('data.id')
            or (payload.get('data') or {}).get('id')
        )
        event_type = request.httprequest.args.get('type') or payload.get('type')
        if not data_id:
            return Response(status=200)
        if not self._valid_signature(data_id):
            _logger.warning('Mercado Pago envió una notificación con firma inválida.')
            return Response(status=401)
        try:
            transaction_model = request.env['xas.tuerp.mercado.pago.transaction'].sudo()
            if event_type == 'payment':
                transaction_model.reconcile_payment(str(data_id))
            elif event_type == 'subscription_authorized_payment':
                transaction_model.reconcile_authorized_payment(str(data_id))
            elif event_type in ('subscription_preapproval', 'preapproval'):
                transaction_model.reconcile_preapproval(str(data_id))
        except Exception:
            _logger.exception('No fue posible procesar el pago Mercado Pago %s.', data_id)
            return Response(status=500)
        return Response(status=200)

    @http.route(
        ['/tu-erp/checkout/<string:result>'], type='http', auth='public',
        methods=['GET'], csrf=False, save_session=False,
    )
    def checkout_return(self, result, token=None, payment_id=None, **kwargs):
        transaction = request.env['xas.tuerp.mercado.pago.transaction'].sudo().search([
            ('xas_return_token', '=', token or ''),
        ], limit=1)
        if not transaction:
            return Response('La referencia del pago no es válida.', status=404)
        if transaction.xas_preapproval_id:
            try:
                transaction.process_preapproval()
            except Exception:
                _logger.exception('No fue posible conciliar la suscripción desde la URL de retorno.')
        elif payment_id:
            try:
                transaction.process_payment(str(payment_id))
            except Exception:
                _logger.exception('No fue posible conciliar el pago desde la URL de retorno.')
        approved = transaction.xas_status == 'approved'
        title = 'Suscripción registrada' if transaction.xas_preapproval_status == 'authorized' else ('Pago aprobado' if approved else 'Pago en verificación')
        message = (
            'La solicitud fue registrada correctamente. En cuanto se confirme el pago, '
            'podrás contar con los beneficios de tu plan.'
            if transaction.xas_preapproval_status == 'authorized'
            else ('Tu plan ya fue activado.' if approved
                  else 'Aún no confirmamos el pago. El plan se activará al recibir la confirmación de Mercado Pago.')
        )
        access_url = (transaction.xas_instance_id.xas_access_url or '/web').strip()
        if not (access_url.startswith('https://') or access_url.startswith('/')):
            access_url = '/web'
        safe_access_url = html_lib.escape(access_url, quote=True)
        html_document = '''<!doctype html><html lang="es"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title></head>
        <body style="font-family:Arial,sans-serif;background:#f4f6f8;padding:48px">
        <main style="max-width:620px;margin:auto;background:white;padding:40px;border-radius:14px;
        box-shadow:0 12px 30px rgba(20,31,51,.12)"><h1>%s</h1><p>%s</p>
        <a href="%s" style="display:inline-block;margin-top:20px;padding:14px 24px;background:#76506f;
        color:white;text-decoration:none;border-radius:6px">Volver a TU ERP</a></main></body></html>''' % (
            title, title, message, safe_access_url,
        )
        return Response(html_document, content_type='text/html; charset=utf-8')
