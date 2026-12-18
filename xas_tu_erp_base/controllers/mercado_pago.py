# -*- coding: utf-8 -*-

import hashlib
import hmac
import html as html_lib
import logging

from werkzeug.wrappers import Response

from odoo import api, http, SUPERUSER_ID
from odoo.http import request
from odoo.modules.registry import Registry


_logger = logging.getLogger(__name__)
ADMIN_DATABASE = 'ADMIN_TU_ERP'


class TuErpMercadoPagoController(http.Controller):
    """Recibe callbacks antes de que Odoo haya seleccionado una base de datos."""

    @staticmethod
    def _requested_admin_database():
        database_name = (request.httprequest.args.get('db') or '').strip()
        return database_name if database_name == ADMIN_DATABASE else False

    @staticmethod
    def _valid_signature(env, data_id):
        params = env['ir.config_parameter'].sudo()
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
        '/tu-erp/mercado-pago/webhook', type='http', auth='none',
        methods=['POST'], csrf=False, save_session=False,
    )
    def mercado_pago_webhook(self, **kwargs):
        database_name = self._requested_admin_database()
        if not database_name:
            return Response(status=404)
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
        try:
            with Registry(database_name).cursor() as cursor:
                env = api.Environment(cursor, SUPERUSER_ID, {})
                if not self._valid_signature(env, data_id):
                    _logger.warning('Mercado Pago envió una notificación con firma inválida.')
                    return Response(status=401)
                transaction_model = env['xas.tuerp.mercado.pago.transaction'].sudo()
                if event_type == 'payment':
                    transaction_model.reconcile_payment(str(data_id))
                elif event_type in ('subscription_preapproval', 'preapproval'):
                    transaction_model.reconcile_preapproval(str(data_id))
                cursor.commit()
        except Exception:
            _logger.exception('No fue posible procesar el pago Mercado Pago %s.', data_id)
            return Response(status=500)
        return Response(status=200)

    @http.route(
        ['/tu-erp/checkout/<string:result>'], type='http', auth='none',
        methods=['GET'], csrf=False, save_session=False,
    )
    def checkout_return(self, result, token=None, payment_id=None, **kwargs):
        database_name = self._requested_admin_database()
        if not database_name:
            return Response('La base administrativa no es válida.', status=404)
        with Registry(database_name).cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            transaction = env['xas.tuerp.mercado.pago.transaction'].sudo().search([
                ('xas_return_token', '=', token or ''),
            ], limit=1)
            if not transaction:
                return Response('La referencia del pago no es válida.', status=404)
            if transaction.xas_preapproval_id:
                try:
                    transaction.process_preapproval()
                    cursor.commit()
                except Exception:
                    cursor.rollback()
                    _logger.exception('No fue posible conciliar la suscripción desde la URL de retorno.')
                    transaction = env['xas.tuerp.mercado.pago.transaction'].sudo().browse(transaction.id)
            elif payment_id:
                try:
                    transaction.process_payment(str(payment_id))
                    cursor.commit()
                except Exception:
                    cursor.rollback()
                    _logger.exception('No fue posible conciliar el pago desde la URL de retorno.')
                    transaction = env['xas.tuerp.mercado.pago.transaction'].sudo().browse(
                        transaction.id,
                    )
            approved = transaction.xas_status == 'approved'
            title = 'Suscripción registrada' if transaction.xas_preapproval_status == 'authorized' else ('Pago aprobado' if approved else 'Pago en verificación')
            message = (
                'Mercado Pago autorizó los cobros mensuales. Activaremos el plan al confirmar el primer pago.'
                if transaction.xas_preapproval_status == 'authorized'
                else ('Tu plan ya fue activado.' if approved
                      else 'Aún no confirmamos el pago. El plan se activará al recibir la confirmación de Mercado Pago.')
            )
            access_url = (transaction.xas_instance_id.xas_access_url or '/web').strip()
            if not (access_url.startswith('https://') or access_url.startswith('http://') or access_url.startswith('/')):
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
