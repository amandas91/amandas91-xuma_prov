"""SW is authoritative for parent capacity; client entitlements remain local."""
import logging
from odoo import api, fields, models
from odoo.exceptions import UserError
from .inventory import central_only

_logger = logging.getLogger(__name__)


class StockSync(models.Model):
    _inherit = 'xas.sw.stock'

    xas_remote_committed = fields.Integer(string='Pendiente de respaldar en SW', readonly=True,
        help='Derechos locales aún no cubiertos por saldo remoto de la hija. Las entregas inciertas se descuentan conservadoramente.')
    xas_remote_sellable = fields.Integer(string='Disponible para nuevas bolsas', readonly=True,
        help='Máximo de cero y saldo actual de la cuenta central SW menos derechos locales aún pendientes de respaldar. No resta de nuevo las bolsas entregadas.')
    xas_remote_used = fields.Integer(string='Usados de la cuenta central SW', readonly=True)
    xas_remote_assigned = fields.Integer(string='Total asignado a la cuenta central SW', readonly=True,
        help='stampsAssigned de la cuenta central. Incluye su dotación total; no representa únicamente lo distribuido a hijas.')

    xas_reorder_point = fields.Integer(string='Punto de reorden', compute='_compute_reorder',
        help='Umbral configurable por ambiente. Cero desactiva el aviso; no compra timbres automáticamente.')
    xas_reorder_status = fields.Selection([('disabled', 'Sin umbral configurado'),
        ('low', 'Reponer timbres'), ('ok', 'Inventario suficiente')],
        string='Reposición', compute='_compute_reorder')

    @api.depends('xas_remote_sellable', 'xas_environment', 'xas_remote_at')
    def _compute_reorder(self):
        params = self.env['ir.config_parameter'].sudo()
        for stock in self:
            point = max(0, int(params.get_param(
                'xas_sw_cfdi.%s.reorder_point' % stock.xas_environment, '0')))
            stock.xas_reorder_point = point
            stock.xas_reorder_status = ('disabled' if not point else
                'low' if stock.xas_remote_sellable <= point else 'ok')

    @staticmethod
    def _balance(data):
        value = data.get('stampsBalance') if isinstance(data, dict) else None
        if (not isinstance(data, dict) or data.get('isUnlimited') is not False
                or isinstance(value, bool) or not isinstance(value, int) or value < 0):
            raise UserError('SW no devolvió un saldo limitado válido. No se autorizarán nuevas bolsas con una lectura anterior.')
        return value

    def _sync_remote(self):
        self.ensure_one()
        central_only(self.env)
        stock = self._locked(self.xas_environment)
        wallets = self.env['xas.sw.wallet'].search([('xas_environment', '=', stock.xas_environment)])
        wallets.invalidate_recordset()
        children = self.env['xas.sw.child.account'].search([('xas_wallet_id', 'in', wallets.ids)])
        obligations = 0
        # Child first and parent last: a concurrent transfer cannot be counted in both.
        for wallet in wallets:
            owed = wallet._remote_owed()
            if not owed:
                continue
            child = children.filtered(lambda c: c.xas_wallet_id == wallet)
            funded = 0
            if child and child.xas_state == 'ready':
                data = child._request('GET', '/management/v2/api/dealers/balance/users/' + child.xas_user_id).get('data')
                if not isinstance(data, dict) or data.get('idUser') != child.xas_user_id:
                    raise UserError('No se confirmó la identidad de una cuenta de timbrado; no se usará un saldo anterior.')
                funded = self._balance(data)
            uncertain = (child and child.xas_funding_pending) or self.env['xas.sw.order'].search_count([
                ('xas_wallet_id', '=', wallet.id), ('xas_state', '=', 'credited'),
                ('xas_sw_delivery_state', 'in', ['sending', 'uncertain'])])
            obligations += owed if uncertain else max(0, owed - funded)
        connection = self.env['xas.sw.child.account'].new({'xas_environment': stock.xas_environment})
        data = connection._request('GET', '/management/v2/api/users/balance').get('data')
        balance = self._balance(data)
        counters = [data.get(key) for key in ('stampsUsed', 'stampsAssigned')]
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in counters):
            raise UserError('SW no devolvió contadores válidos de consumo y asignación.')
        sellable = max(0, balance - obligations)
        owed = sum(w._remote_owed() for w in wallets)
        stock._change(xas_remote_balance=balance, xas_remote_at=fields.Datetime.now(),
            xas_remote_committed=obligations, xas_remote_sellable=sellable,
            xas_remote_used=counters[0], xas_remote_assigned=counters[1],
            xas_sync_adjustment=sellable + stock.xas_consumed + owed - stock.xas_purchased)
        return stock

    @api.model
    def _cron_sync_remote(self):
        central = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        if self.env.cr.dbname != central:
            return
        params = self.env['ir.config_parameter'].sudo()
        for environment in ('test', 'production'):
            if params.get_param('xas_sw_cfdi.%s.token' % environment):
                try:
                    with self.env.cr.savepoint():
                        self._locked(environment)._sync_remote()
                except UserError:
                    _logger.warning('No se actualizó la disponibilidad SW de %s; las compras requieren una nueva consulta.', environment)
