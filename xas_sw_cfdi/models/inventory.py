"""Libro central. Ningún cliente modifica directamente un saldo."""
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from .common import normalize_rfc


def central_only(env):
    configured = env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
    if env.cr.dbname != configured:
        raise AccessError('Esta operación sólo está disponible en la base administradora de timbres.')


class Protected(models.AbstractModel):
    _name = 'xas.sw.protected'
    _description = 'Registro de timbres protegido'

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError('Utiliza las operaciones del servicio de timbres.')

    def write(self, vals):
        raise AccessError('El registro de timbres no se puede alterar directamente.')

    def unlink(self):
        raise AccessError('El historial de timbres no se elimina.')

    def _create_internal(self, values):
        central_only(self.env)
        return super(Protected, self.sudo()).create(values)

    def _write_internal(self, values):
        central_only(self.env)
        return super(Protected, self.sudo()).write(values)


class Plan(models.Model):
    _name = 'xas.sw.plan'
    _description = 'Bolsa de timbres'
    _order = 'xas_quantity, id'
    name = fields.Char(string='Nombre', required=True)
    active = fields.Boolean(default=True)
    xas_quantity = fields.Integer(string='Timbres', required=True)
    xas_price = fields.Monetary(string='Precio final a cobrar', currency_field='xas_currency_id', required=True)
    xas_currency_id = fields.Many2one('res.currency', default=lambda s: s.env.ref('base.MXN'), required=True)
    xas_demo = fields.Boolean(string='Ejemplo: sólo pruebas', default=True)
    _positive = models.Constraint('CHECK(xas_quantity > 0 AND xas_price > 0)', 'Cantidad y precio deben ser positivos.')

    @api.constrains('xas_currency_id')
    def _check_currency(self):
        if any(plan.xas_currency_id.name != 'MXN' for plan in self):
            raise UserError('Las bolsas se cobran en MXN.')

    @api.model_create_multi
    def create(self, vals_list):
        central_only(self.env)
        return super().create(vals_list)

    def write(self, vals):
        central_only(self.env)
        return super().write(vals)

    def unlink(self):
        raise UserError('Archiva la bolsa para conservar el historial de compras.')


class Stock(models.Model):
    _name = 'xas.sw.stock'
    _inherit = 'xas.sw.protected'
    _description = 'Inventario central de timbres'
    _rec_name = 'xas_environment'
    xas_environment = fields.Selection([('test', 'Pruebas'), ('production', 'Producción')], required=True)
    xas_purchased = fields.Integer(string='Adquiridos')
    xas_sync_adjustment = fields.Integer(string='Conciliación de capacidad SW', readonly=True,
        help='Ajuste técnico del respaldo disponible según SW y obligaciones locales. No registra una compra ni cambia el saldo de los clientes.')
    xas_consumed = fields.Integer(string='Consumidos')
    xas_reserved = fields.Integer(string='Reservados en SW')
    xas_available = fields.Integer(string='Disponibles', compute='_compute_available')
    xas_remote_balance = fields.Integer(string='Saldo informado por SW', readonly=True)
    xas_remote_at = fields.Datetime(string='Última consulta SW', readonly=True)
    _environment_unique = models.Constraint('UNIQUE(xas_environment)', 'Ya existe el inventario de este ambiente.')
    _nonnegative = models.Constraint('CHECK(xas_purchased + xas_sync_adjustment >= xas_consumed + xas_reserved AND xas_consumed >= 0 AND xas_reserved >= 0)', 'El inventario no puede ser negativo.')

    @api.depends('xas_purchased', 'xas_sync_adjustment', 'xas_consumed', 'xas_reserved')
    def _compute_available(self):
        for stock in self:
            stock.xas_available = stock.xas_purchased + stock.xas_sync_adjustment - stock.xas_consumed - stock.xas_reserved

    @api.model
    def _locked(self, environment):
        central_only(self.env)
        self.env.cr.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('xas-sw-stock:' + environment,))
        stock = self.search([('xas_environment', '=', environment)], limit=1)
        if not stock:
            stock = self._create_internal({'xas_environment': environment})
        self.env.cr.execute('SELECT id FROM xas_sw_stock WHERE id=%s FOR UPDATE', (stock.id,))
        stock.invalidate_recordset()
        return stock

    def _change(self, **values):
        return self._write_internal(values)

    def _free_to_sell(self):
        self.ensure_one()
        self._sync_remote()
        return self.xas_remote_sellable


class Receipt(models.Model):
    _name = 'xas.sw.receipt'
    _description = 'Compra de timbres a SW'
    name = fields.Char(string='Referencia SW', required=True)
    xas_environment = fields.Selection([('test', 'Pruebas'), ('production', 'Producción')], required=True, default='test')
    xas_quantity = fields.Integer(string='Timbres recibidos', required=True)
    xas_cost = fields.Monetary(string='Costo', currency_field='xas_currency_id')
    xas_currency_id = fields.Many2one('res.currency', default=lambda s: s.env.ref('base.MXN'), required=True)
    xas_state = fields.Selection([('draft', 'Borrador'), ('posted', 'Registrado')], default='draft', readonly=True)
    xas_posted_by = fields.Many2one('res.users', string='Registró', readonly=True)
    _reference_unique = models.Constraint('UNIQUE(name, xas_environment)', 'Esta compra ya fue registrada.')
    _positive = models.Constraint('CHECK(xas_quantity > 0 AND xas_cost >= 0)', 'Indica cantidad positiva y costo no negativo.')

    @api.model_create_multi
    def create(self, vals_list):
        central_only(self.env)
        if any(v.get('xas_state', 'draft') != 'draft' or v.get('xas_posted_by') for v in vals_list):
            raise AccessError('Confirma la compra con el botón Registrar.')
        return super().create(vals_list)

    def write(self, vals):
        central_only(self.env)
        if any(r.xas_state == 'posted' for r in self) or set(vals) & {'xas_state', 'xas_posted_by'}:
            raise AccessError('Una compra registrada no se modifica.')
        return super().write(vals)

    def unlink(self):
        central_only(self.env)
        if any(r.xas_state == 'posted' for r in self):
            raise AccessError('No se elimina una compra registrada.')
        return super().unlink()

    def action_post(self):
        central_only(self.env)
        self.check_access('write')
        for receipt in self:
            stock = self.env['xas.sw.stock']._locked(receipt.xas_environment)
            self.env.cr.execute('SELECT id FROM xas_sw_receipt WHERE id=%s FOR UPDATE', (receipt.id,))
            receipt.invalidate_recordset()
            if receipt.xas_state == 'posted':
                continue
            values = {'xas_purchased': stock.xas_purchased + receipt.xas_quantity}
            if stock.xas_remote_at:
                values['xas_sync_adjustment'] = stock.xas_sync_adjustment - receipt.xas_quantity
            stock._change(**values)
            super(Receipt, receipt).write({'xas_state': 'posted', 'xas_posted_by': self.env.uid})
        return True


class Wallet(models.Model):
    _name = 'xas.sw.wallet'
    _inherit = 'xas.sw.protected'
    _description = 'Saldo por base y RFC'
    _rec_name = 'xas_rfc'
    xas_database = fields.Char(string='Base', required=True, index=True)
    xas_rfc = fields.Char(string='RFC', required=True, index=True)
    xas_environment = fields.Selection([('test', 'Pruebas'), ('production', 'Producción')], required=True)
    xas_balance = fields.Integer(string='Disponibles', readonly=True)
    xas_reserved = fields.Integer(string='Reservados', readonly=True)
    xas_consumed = fields.Integer(string='Consumidos', readonly=True)
    xas_blocked = fields.Boolean(string='Bloqueado por revisión de pago', readonly=True)
    _identity_unique = models.Constraint('UNIQUE(xas_database, xas_rfc, xas_environment)', 'Ya existe el saldo de esta base y RFC.')
    _nonnegative = models.Constraint('CHECK(xas_balance >= 0 AND xas_reserved >= 0 AND xas_consumed >= 0)', 'El saldo no puede ser negativo.')

    @api.model
    def _get(self, database, rfc, environment):
        central_only(self.env)
        rfc = normalize_rfc(rfc)
        # El inventario ya está bloqueado: serializa creación y todos los movimientos.
        wallet = self.search([('xas_database', '=', database), ('xas_rfc', '=', rfc), ('xas_environment', '=', environment)], limit=1)
        if wallet:
            wallet.invalidate_recordset()
            return wallet
        return self._create_internal({'xas_database': database, 'xas_rfc': rfc, 'xas_environment': environment})

    def _move(self, key, kind, quantity, reference, company='', uuid=''):
        self.ensure_one()
        if quantity <= 0:
            raise UserError('El movimiento debe tener una cantidad positiva.')
        ledger = self.env['xas.sw.ledger']
        if ledger.search_count([('xas_key', '=', key)]):
            return
        balance, reserved, consumed = self.xas_balance, self.xas_reserved, self.xas_consumed
        if kind == 'credit':
            balance += quantity
        elif kind == 'test_debit':
            if self.xas_environment != 'test' or balance < quantity:
                raise UserError('Sólo se puede retirar saldo disponible del ambiente de pruebas.')
            balance -= quantity
        elif kind == 'reserve':
            if self.xas_blocked or balance < quantity:
                raise UserError('Saldo insuficiente o bloqueado para este RFC y base.')
            balance -= quantity
            reserved += quantity
        elif kind == 'consume':
            reserved -= quantity
            consumed += quantity
        elif kind == 'release':
            reserved -= quantity
            balance += quantity
        else:
            raise UserError('Movimiento no permitido.')
        self._write_internal({'xas_balance': balance, 'xas_reserved': reserved, 'xas_consumed': consumed})
        ledger._create_internal({'xas_wallet_id': self.id, 'xas_key': key, 'xas_kind': kind,
            'xas_quantity': quantity, 'xas_reference': reference, 'xas_company': company, 'xas_uuid': uuid,
            'xas_balance_after': balance, 'xas_reserved_after': reserved})

    def _remote_owed(self):
        self.ensure_one()
        return self.xas_balance + self.xas_reserved

    def _block(self):
        self._write_internal({'xas_blocked': True})


class Ledger(models.Model):
    _name = 'xas.sw.ledger'
    _inherit = 'xas.sw.protected'
    _description = 'Movimientos inalterables de timbres'
    _order = 'id desc'
    xas_wallet_id = fields.Many2one('xas.sw.wallet', required=True, ondelete='restrict', string='Saldo')
    xas_key = fields.Char(required=True, index=True, string='Clave única')
    xas_kind = fields.Selection([('credit', 'Compra cliente'), ('reserve', 'Reserva'), ('consume', 'Consumo'),
        ('release', 'Liberación'), ('test_debit', 'Retiro de saldo de prueba')], required=True, string='Movimiento')
    xas_quantity = fields.Integer(string='Timbres', required=True)
    xas_reference = fields.Char(string='Referencia')
    xas_company = fields.Char(string='Empresa emisora')
    xas_uuid = fields.Char(string='UUID')
    xas_balance_after = fields.Integer(string='Saldo después')
    xas_reserved_after = fields.Integer(string='Reservado después')
    _key_unique = models.Constraint('UNIQUE(xas_key)', 'El movimiento ya fue procesado.')
