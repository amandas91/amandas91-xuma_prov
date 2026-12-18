"""Entrega durable de bolsas después del commit que confirma el pago."""
import logging
from uuid import uuid4
from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import UserError
from odoo.modules.registry import Registry
from .inventory import central_only
from .child_account import account_lock

_logger = logging.getLogger(__name__)


def deliver_committed(database, order_id):
    # No conservar el env/cursor del webhook: su pago ya está confirmado.
    try:
        with Registry(database).cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            order = env['xas.sw.order'].browse(order_id).exists()
            if order:
                order._deliver_sw()
    except Exception:
        # El cron recupera pendientes. Nunca imprimir credenciales/respuesta PAC.
        _logger.warning('La entrega SW de la orden %s requiere seguimiento.', order_id)


class OrderDelivery(models.Model):
    _inherit = 'xas.sw.order'

    xas_sw_delivery_state = fields.Selection([
        ('legacy', 'Histórica: sin entrega de bolsa'), ('pending', 'Pendiente de abono'),
        ('sending', 'Abono enviado'), ('done', 'Bolsa abonada en SW'),
        ('uncertain', 'Requiere conciliación: no reenviar')], default='legacy', readonly=True,
        string='Entrega a SW', help='La acreditación comercial y el abono remoto son operaciones distintas. Una respuesta incierta nunca se reenvía automáticamente.')
    xas_sw_delivery_reference = fields.Char(string='Referencia de abono SW', readonly=True, copy=False)
    xas_sw_delivery_at = fields.Datetime(string='Último intento de abono SW', readonly=True, copy=False)
    xas_sw_delivery_detail = fields.Text(string='Detalle de entrega SW', readonly=True, copy=False)
    xas_sw_delivery_before = fields.Integer(string='Saldo SW antes del abono', readonly=True, copy=False)
    xas_sw_delivery_after = fields.Integer(string='Saldo SW tras el abono', readonly=True, copy=False)

    def _checkout_progress_state(self):
        self.ensure_one()
        if self.xas_state == 'review':
            return 'review'
        if self.xas_state == 'credited' and self.xas_sw_delivery_state == 'done':
            return 'done'
        if self.xas_state in ('credited', 'paid_waiting_stock'):
            return 'delivery'
        return 'pending'

    def _queue_sw_delivery(self):
        self.ensure_one()
        central_only(self.env)
        self.env.cr.execute('SELECT id FROM xas_sw_order WHERE id=%s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        if self.xas_state != 'credited' or self.xas_quantity < 1:
            raise UserError('Sólo se entrega una compra acreditada.')
        if self.xas_sw_delivery_state != 'legacy':
            return
        self._write_internal({'xas_sw_delivery_state': 'pending',
            'xas_sw_delivery_reference': 'TUERP-BOLSA-%s-%s' % (self.id, uuid4()),
            'xas_sw_delivery_detail': 'Compra acreditada; pendiente de abonar la bolsa completa.'})
        database, order_id = self.env.cr.dbname, self.id
        self.env.cr.postcommit.add(lambda: deliver_committed(database, order_id))

    def _deliver_sw(self):
        self.ensure_one()
        central_only(self.env)
        wallet = self.xas_wallet_id
        identity = '%s:%s:%s' % (wallet.xas_database, wallet.xas_rfc, wallet.xas_environment)
        with account_lock(self.env, identity):
            self.env['xas.sw.stock']._locked(wallet.xas_environment)
            self.env.cr.execute('SELECT id FROM xas_sw_order WHERE id=%s FOR UPDATE', (self.id,))
            self.invalidate_recordset()
            if self.xas_state != 'credited' or self.xas_sw_delivery_state in ('legacy', 'done', 'uncertain'):
                return
            if self.xas_sw_delivery_state == 'sending':
                self._write_internal({'xas_sw_delivery_state': 'uncertain',
                    'xas_sw_delivery_detail': 'El proceso se interrumpió tras guardar el envío. Concilia la referencia en SW; no se reenviará.'})
                self.env.cr.commit()
                return
            other = self.search_count([('xas_wallet_id','=',wallet.id),('id','!=',self.id),
                ('xas_sw_delivery_state','in',['sending','uncertain'])])
            if other:
                return
            child = self.env['xas.sw.child.account'].search([('xas_wallet_id','=',wallet.id)],limit=1)
            try:
                if not child or child.xas_state != 'ready' or child.xas_funding_pending:
                    raise UserError('Revisa el alta de la cuenta o un abono anterior pendiente.')
                wallet.invalidate_recordset()
                if wallet.xas_blocked or wallet.xas_balance < self.xas_quantity:
                    raise UserError('El saldo local está bloqueado o requiere revisar ajustes antes de entregar la bolsa.')
                data = child._request('GET','/management/v2/api/dealers/balance/users/'+child.xas_user_id).get('data') or {}
                balance = data.get('stampsBalance')
                if data.get('idUser') != child.xas_user_id or data.get('isUnlimited') is not False or isinstance(balance,bool) or not isinstance(balance,int) or balance < 0:
                    raise UserError('No se confirmó la identidad y el saldo de la cuenta limitada.')
                parent = child._request('GET','/management/v2/api/users/balance').get('data') or {}
                parent_balance = parent.get('stampsBalance')
                if parent.get('isUnlimited') is not True and (
                        isinstance(parent_balance,bool) or not isinstance(parent_balance,int) or parent_balance < self.xas_quantity):
                    raise UserError('La cuenta distribuidora aún no tiene saldo remoto suficiente.')
            except UserError:
                self._write_internal({'xas_sw_delivery_detail': 'No se envió el abono. Revisa cuenta, saldo, credenciales y conexión; se reintentará sin volver a acreditar la compra.'})
                self.env.cr.commit()
                return
            quantity, reference = self.xas_quantity, self.xas_sw_delivery_reference
            self._write_internal({'xas_sw_delivery_state':'sending', 'xas_sw_delivery_at':fields.Datetime.now(),
                'xas_sw_delivery_before':balance,'xas_sw_delivery_detail':'Intención de abono guardada antes de enviar a SW.'})
            child._write_internal({'xas_funding_pending':True,'xas_funding_reference':reference})
            self.env.cr.commit()
            try:
                body = child._request('POST','/management/v2/api/dealers/users/'+child.xas_user_id+'/stamps',
                    payload={'stamps':quantity,'comment':reference})
                after = body.get('data')
                if isinstance(after,bool) or not isinstance(after,int) or after != balance + quantity:
                    raise UserError('Respuesta de abono no verificable.')
                self._write_internal({'xas_sw_delivery_state':'done','xas_sw_delivery_after':after,
                    'xas_sw_delivery_detail':'SW confirmó el abono de la bolsa completa. No se modificó de nuevo el saldo local.'})
                child._write_internal({'xas_funding_pending':False})
                self.env.cr.commit()
            except Exception:
                self.env.cr.rollback()
                self._write_internal({'xas_sw_delivery_state':'uncertain',
                    'xas_sw_delivery_detail':'SW no confirmó el resultado. Revisa la referencia en su historial; no se reenviará ni se acreditará otra vez.'})
                self.env.cr.commit()

    def action_deliver_sw(self):
        central_only(self.env)
        self.check_access('read')
        self.env.cr.commit()
        for order in self:
            deliver_committed(self.env.cr.dbname,order.id)
        return {'type':'ir.actions.client','tag':'reload'}

    @api.model
    def _cron_deliver_sw(self):
        if self.env.cr.dbname != self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db','ADMIN_TU_ERP'):
            return
        for order in self.search([('xas_state','=','credited'),('xas_sw_delivery_state','in',['pending','sending'])],order='xas_sw_delivery_at,id',limit=20):
            deliver_committed(self.env.cr.dbname,order.id)
