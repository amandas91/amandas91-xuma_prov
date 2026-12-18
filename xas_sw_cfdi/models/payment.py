import secrets
from decimal import Decimal
from urllib.parse import urlsplit
import requests

from odoo import api, fields, models
from odoo.exceptions import UserError
from .common import preference_checkout_url, payment_matches
from .inventory import central_only


class Order(models.Model):
    _name = 'xas.sw.order'
    _inherit = 'xas.sw.protected'
    _description = 'Compra de bolsa con Mercado Pago'
    _rec_name = 'xas_reference'
    _order = 'id desc'
    xas_reference = fields.Char(string='Referencia', required=True, index=True)
    xas_wallet_id = fields.Many2one('xas.sw.wallet', string='Base y RFC', required=True, ondelete='restrict')
    xas_plan_id = fields.Many2one('xas.sw.plan', string='Bolsa', required=True, ondelete='restrict')
    xas_quantity = fields.Integer(string='Timbres', required=True)
    xas_amount = fields.Monetary(string='Total cobrado', currency_field='xas_currency_id', required=True)
    xas_currency_id = fields.Many2one('res.currency', required=True)
    xas_sandbox = fields.Boolean(string='Pago de prueba')
    xas_collector = fields.Char(string='Cuenta vendedora MP', required=True)
    xas_state = fields.Selection([('pending', 'Pendiente de pago'), ('paid_waiting_stock', 'Pagado: falta inventario'),
        ('credited', 'Timbres acreditados'), ('review', 'Reembolso o disputa: revisar')], default='pending', string='Estado', readonly=True)
    xas_payment_id = fields.Char(string='Pago MP', index=True)
    xas_preference_id = fields.Char(string='Preferencia MP')
    xas_last_checked = fields.Datetime(string='Última conciliación', default='1970-01-01 00:00:00', readonly=True)
    xas_checkout_url = fields.Char(string='Enlace de pago', groups='base.group_system')
    _reference_unique = models.Constraint('UNIQUE(xas_reference)', 'Referencia de compra duplicada.')
    _payment_unique = models.Constraint('UNIQUE(xas_payment_id)', 'Este pago ya pertenece a otra compra.')

    @api.model
    def _webhook_secret(self):
        central_only(self.env)
        params = self.env['ir.config_parameter'].sudo()
        environment = params.get_param('xas_sw_cfdi.environment', 'test')
        return (params.get_param('xas_sw_cfdi.%s.mp_webhook_secret' % environment, '')
            or params.get_param('xas_tu_erp_administrator.mp_webhook_secret', '')).strip()

    @api.model
    def _configuration(self):
        central_only(self.env)
        params = self.env['ir.config_parameter'].sudo()
        token = params.get_param('xas_tu_erp_administrator.mp_access_token', '')
        public = params.get_param('xas_tu_erp_administrator.mp_public_url', '').rstrip('/')
        secret = self._webhook_secret()
        collector = params.get_param('xas_sw_cfdi.mp_collector', '')
        sandbox = params.get_param('xas_sw_cfdi.environment', 'test') == 'test'
        parsed = urlsplit(public)
        if not token or not secret or not collector or parsed.scheme != 'https' or not parsed.hostname or parsed.query or parsed.fragment or parsed.username:
            raise UserError('Configura Mercado Pago, su firma Webhook, la URL pública HTTPS y el ID vendedor en Administración.')
        if token.startswith('APP_USR-'):
            self._verify_seller_environment(token, collector, sandbox)
        elif sandbox and not token.startswith('TEST-'):
            raise UserError('Configura credenciales del vendedor de pruebas de Mercado Pago en Administración.')
        if not sandbox and token.startswith('TEST-'):
            raise UserError('No se permiten credenciales TEST en producción.')
        return token, public, collector, sandbox

    @api.model
    def _verify_seller_environment(self, token, collector, sandbox):
        # Checkout Pro usa APP_USR también para vendedores de prueba. El
        # prefijo no demuestra el ambiente: confirmar identidad con MP.
        try:
            response = requests.request('GET', 'https://api.mercadopago.com/users/me',
                headers={'Authorization': 'Bearer ' + token}, timeout=(5, 20), allow_redirects=False)
            response.raise_for_status()
            account = response.json()
            if not isinstance(account, dict) or not isinstance(account.get('tags'), list):
                raise ValueError()
        except (requests.RequestException, ValueError):
            raise UserError('No se pudo verificar el vendedor de Mercado Pago. No se creó ningún pago.') from None
        if str(account.get('id')) != str(collector):
            raise UserError('El ID vendedor configurado no corresponde a la credencial de Mercado Pago.')
        is_test = 'test_user' in account['tags']
        if sandbox != is_test:
            raise UserError('El vendedor de Mercado Pago no corresponde al ambiente seleccionado. '
                'Pruebas requiere una cuenta de prueba y Producción una cuenta real.')

    @api.model
    def _request(self, method, path, payload=None, key=None):
        token, _public, _collector, _sandbox = self._configuration()
        headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
        if key:
            headers['X-Idempotency-Key'] = key
        try:
            response = requests.request(method, 'https://api.mercadopago.com' + path,
                json=payload, headers=headers, timeout=(5, 25), allow_redirects=False)
            response.raise_for_status()
            if response.status_code not in (200, 201):
                raise ValueError('Respuesta inesperada')
            return response.json()
        except (requests.RequestException, ValueError):
            # Nunca incluir tokens, XML, credenciales ni respuesta del proveedor.
            raise UserError('No se pudo consultar Mercado Pago. Puedes volver a intentarlo.') from None

    @api.model
    def _new_checkout(self, wallet, plan):
        _token, public, collector, sandbox = self._configuration()
        if not plan.active or (plan.xas_demo and not sandbox):
            raise UserError('Esta bolsa no está disponible para comprar.')
        if wallet.xas_blocked:
            raise UserError('El saldo está bloqueado por una revisión de pago.')
        stock = self.env['xas.sw.stock']._locked(wallet.xas_environment)
        if stock._free_to_sell() < plan.xas_quantity:
            raise UserError('La cantidad solicitada no está disponible. Contacta a ventas para que podamos reponer los timbres. Bolsa solicitada: %s; disponibles para nuevas bolsas: %s. No se inició ningún cobro.' % (plan.xas_quantity, stock.xas_remote_sellable))
        reference = 'TUERP-SW-' + secrets.token_urlsafe(24)
        order = self._create_internal({'xas_reference': reference, 'xas_wallet_id': wallet.id,
            'xas_plan_id': plan.id, 'xas_quantity': plan.xas_quantity, 'xas_amount': plan.xas_price,
            'xas_currency_id': plan.xas_currency_id.id, 'xas_collector': collector, 'xas_sandbox': sandbox})
        back = public + '/tu-erp/sw/payment-result?reference=' + reference
        payload = {'items': [{'id': reference, 'title': plan.name, 'quantity': 1,
            'currency_id': 'MXN', 'unit_price': float(order.xas_amount)}],
            'external_reference': reference,
            'notification_url': public + '/tu-erp/sw/webhook',
            'back_urls': {state: back for state in ('success', 'pending', 'failure')},
            'auto_return': 'approved', 'metadata': {'xas_sw_order': reference}}
        preference = self._request('POST', '/checkout/preferences', payload, key=reference)
        try:
            url = preference_checkout_url(preference, _token, sandbox)
        except ValueError as error:
            raise UserError(str(error)) from None
        order._write_internal({'xas_preference_id': preference['id'], 'xas_checkout_url': url})
        return {'type': 'ir.actions.act_url', 'url': url, 'target': 'new'}

    def _credit(self):
        self.ensure_one()
        stock = self.env['xas.sw.stock']._locked(self.xas_wallet_id.xas_environment)
        self.env.cr.execute('SELECT id FROM xas_sw_order WHERE id=%s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        if self.xas_state != 'paid_waiting_stock':
            return
        if stock._free_to_sell() < self.xas_quantity:
            return
        wallet = self.xas_wallet_id
        wallet.invalidate_recordset()
        if wallet.xas_blocked:
            return
        wallet._move('payment:' + self.xas_payment_id, 'credit', self.xas_quantity, self.xas_reference)
        self._write_internal({'xas_state': 'credited'})
        self._queue_sw_delivery()

    @api.model
    def _reconcile_payment(self, payment_id):
        central_only(self.env)
        if not str(payment_id).isdigit() or len(str(payment_id)) > 40:
            raise UserError('Identificador de pago inválido.')
        payment = self._request('GET', '/v1/payments/' + str(payment_id))
        if str(payment.get('id')) != str(payment_id):
            raise UserError('El pago recibido no coincide con el consultado.')
        order = self.search([('xas_reference', '=', payment.get('external_reference') or '')], limit=1)
        if not order:
            return
        # Orden global de locks: inventario, compra y saldo.
        self.env['xas.sw.stock']._locked(order.xas_wallet_id.xas_environment)
        self.env.cr.execute('SELECT id FROM xas_sw_order WHERE id=%s FOR UPDATE', (order.id,))
        order.invalidate_recordset()
        if order.xas_payment_id and order.xas_payment_id != str(payment_id):
            # Un segundo pago no vuelve a acreditar; queda visible para atención.
            return
        if payment.get('external_reference') != order.xas_reference or str(payment.get('collector_id')) != order.xas_collector:
            raise UserError('El pago no corresponde al vendedor o a la compra.')
        reversed_payment = payment.get('status') in ('refunded', 'charged_back') or Decimal(str(payment.get('transaction_amount_refunded', 0))) > 0
        if reversed_payment:
            if order.xas_state in ('credited', 'paid_waiting_stock'):
                order.xas_wallet_id._block()
                order._write_internal({'xas_state': 'review'})
            return
        verified_test_seller = False
        if order.xas_sandbox and payment.get('live_mode') is True:
            # Checkout Pro puede informar live_mode=True para cuentas ficticias.
            # Aceptarlo sólo tras verificar con MP el vendedor de esta compra.
            token, _public, _collector, sandbox = self._configuration()
            if sandbox and token.startswith('APP_USR-'):
                self._verify_seller_environment(token, order.xas_collector, True)
                verified_test_seller = True
        if not payment_matches(payment, order.xas_reference, order.xas_amount, order.xas_sandbox,
                order.xas_collector, verified_test_seller=verified_test_seller):
            return
        if order.xas_state == 'pending':
            order._write_internal({'xas_payment_id': str(payment_id), 'xas_state': 'paid_waiting_stock'})
        order._credit()

    def action_reconcile(self):
        central_only(self.env)
        self.check_access('read')
        for order in self:
            if order.xas_payment_id:
                self._reconcile_payment(order.xas_payment_id)
            else:
                # La redirección del navegador nunca acredita saldo.
                result = self._request('GET', '/v1/payments/search?external_reference=' + order.xas_reference)
                for payment in result.get('results', [])[:10]:
                    self._reconcile_payment(str(payment['id']))
        return True

    @api.model
    def _cron_reconcile(self):
        configured = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        if self.env.cr.dbname != configured:
            return
        for order in self.search([('xas_state', 'in', ['pending', 'paid_waiting_stock'])], order='xas_last_checked, id', limit=20):
            try:
                with self.env.cr.savepoint():
                    order.action_reconcile()
            except UserError:
                pass
            order._write_internal({'xas_last_checked': fields.Datetime.now()})
