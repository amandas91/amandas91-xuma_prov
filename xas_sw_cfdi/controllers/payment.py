"""El Webhook sólo señala un pago: la API de MP decide si se acredita."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from werkzeug.wrappers import Response
from odoo import api, http, SUPERUSER_ID
from odoo.http import request
from odoo.modules.registry import Registry
from odoo.exceptions import UserError
from ..models.common import valid_signature


class Payment(http.Controller):
    @http.route('/tu-erp/sw/webhook', type='http', auth='none', methods=['POST'], csrf=False, save_session=False)
    def webhook(self, **kwargs):
        # No aceptar nombres de base suministrados por el navegador.
        data_id = request.httprequest.args.get('data.id', '')
        if not data_id.isdigit() or len(data_id) > 40:
            return Response(status=400)
        with Registry('ADMIN_TU_ERP').cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            if 'xas.sw.order' not in env:
                return Response(status=404)
            secret = env['xas.sw.order']._webhook_secret()
            if not valid_signature(secret, data_id, request.httprequest.headers.get('x-request-id', ''),
                    request.httprequest.headers.get('x-signature', '')):
                return Response(status=401)
            try:
                env['xas.sw.order']._reconcile_payment(data_id)
                cursor.commit()
            except UserError:
                return Response(status=503)
        return Response(status=200)

    @http.route('/tu-erp/sw/payment-result', type='http', auth='none', methods=['GET'], save_session=False)
    def result(self, **kwargs):
        headers = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
            'X-Content-Type-Options': 'nosniff'}
        if request.httprequest.args.get('check') != '1':
            page = Path(__file__).resolve().parent.parent / 'static/src/payment/result.html'
            return Response(page.read_text(), content_type='text/html; charset=utf-8', headers=headers)
        # The opaque random order reference is a capability, never a sequential ID.
        # No payment/balance is disclosed and no supplied status can credit an order.
        reference = request.httprequest.args.get('reference', '')
        if not re.fullmatch(r'TUERP-SW-[A-Za-z0-9_-]{20,80}', reference):
            return Response(status=404, headers=headers)
        with Registry('ADMIN_TU_ERP').cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            order = env['xas.sw.order'].search([('xas_reference', '=', reference)], limit=1)
            if not order:
                return Response(status=404, headers=headers)
            state = order._checkout_progress_state()
            instance = env['xas.tuerp.customer.instance'].search([
                ('xas_database_name', '=', order.xas_wallet_id.xas_database)], limit=1)
            parsed = urlsplit(instance.xas_access_url or '')
            origin = ('https://' + parsed.netloc if parsed.scheme == 'https' and
                parsed.hostname and parsed.hostname.endswith('.analyticaspace.online') and
                not parsed.username and not parsed.password and not parsed.port else '')
            result = {'state': state, 'client_origin': origin,
                'return_url': origin + '/tu_erp/action-xas_sw_cfdi_client.action_purchase' if origin else ''}
        return Response(json.dumps(result), content_type='application/json', headers=headers)
