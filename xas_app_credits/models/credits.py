"""Central integer-credit ledger. Client databases never own a writable balance."""
from .usage_notes import DEFAULT_USAGE_NOTES
from markupsafe import Markup
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.xas_sw_cfdi.models.inventory import central_only

ENVIRONMENTS = [('test', 'Pruebas'), ('production', 'Producción')]

class Tariff(models.Model):
    _name = 'xas.app.credit.tariff'
    _description = 'Costo por acción premium'
    name = fields.Char(required=True, string='Acción')
    code = fields.Char(required=True, index=True, string='Identificador de integración')
    application = fields.Char(required=True, string='Aplicación')
    units = fields.Integer(required=True, default=1, string='Créditos por operación')
    usage_notes = fields.Html(string='Notas de integración', sanitize=True,
        default=DEFAULT_USAGE_NOTES,
        help='Explica cómo se autorizan, reservan, consumen o devuelven los créditos y qué método utiliza cada paso.')
    active = fields.Boolean(default=True)
    _unique = models.Constraint('UNIQUE(code)', 'La acción ya está registrada.')
    _positive = models.Constraint('CHECK(units > 0)', 'El costo debe ser positivo.')
    @api.model_create_multi
    def create(self, vals_list):
        central_only(self.env)
        return super().create(vals_list)
    def write(self, vals):
        central_only(self.env)
        if 'code' in vals:
            raise UserError('El identificador de integración no puede cambiar; archive la tarifa y cree otra.')
        return super().write(vals)
    def unlink(self):
        raise UserError('Archive la tarifa para conservar su historial.')

class Package(models.Model):
    _name = 'xas.app.credit.package'
    _description = 'Paquete de créditos de aplicaciones'
    _order = 'units, id'
    name = fields.Char(required=True)
    units = fields.Integer(required=True, string='Créditos')
    price = fields.Monetary(required=True, string='Precio final MXN')
    currency_id = fields.Many2one('res.currency', required=True, default=lambda s:s.env.ref('base.MXN'))
    active = fields.Boolean(default=True)
    demo = fields.Boolean(default=True, string='Sólo catálogo de pruebas')
    _positive = models.Constraint('CHECK(units > 0 AND price > 0)', 'Cantidad y precio deben ser positivos.')
    @api.constrains('currency_id')
    def _currency(self):
        if any(r.currency_id.name != 'MXN' for r in self):
            raise UserError('Los paquetes se cobran en MXN.')
    @api.model_create_multi
    def create(self, vals_list):
        central_only(self.env)
        return super().create(vals_list)
    def write(self, vals):
        central_only(self.env)
        return super().write(vals)
    def unlink(self):
        raise UserError('Archive el paquete para conservar las compras.')

class Wallet(models.Model):
    _name = 'xas.app.credit.wallet'
    _inherit = ['xas.sw.protected', 'mail.thread']
    _mail_post_access = 'read'
    _description = 'Créditos de aplicaciones por base'
    _rec_name = 'database'
    database = fields.Char(required=True, index=True, string='Base', tracking=True)
    environment = fields.Selection(ENVIRONMENTS, required=True, string='Ambiente', tracking=True)
    balance = fields.Integer(readonly=True, string='Disponibles', help='Créditos que pueden reservarse en nuevas operaciones. Los reservados ya están descontados de esta cantidad.')
    reserved = fields.Integer(readonly=True, string='Reservados', help='Créditos apartados para operaciones pendientes. Se consumen al confirmar el resultado o se devuelven ante un rechazo comprobado.')
    consumed = fields.Integer(readonly=True, string='Consumidos', help='Total de créditos utilizados en operaciones confirmadas. No incluye reservas pendientes.')
    blocked = fields.Boolean(readonly=True, string='Revisión de pago', tracking=True)
    stamp_fallback = fields.Boolean(readonly=True, string='Usar créditos al agotar timbres')
    stamp_unit_limit = fields.Integer(readonly=True, string='Costo de timbrado aceptado')
    ledger_ids = fields.One2many('xas.app.credit.ledger','wallet_id', string='Movimientos')
    _identity = models.Constraint('UNIQUE(database, environment)', 'Ya existe esta bolsa de créditos.')
    _nonnegative = models.Constraint('CHECK(balance >= 0 AND reserved >= 0 AND consumed >= 0)', 'La bolsa no puede ser negativa.')
    def message_post(self, **kwargs):
        central_only(self.env)
        self.check_access('read')
        return super().message_post(**kwargs)

    @api.model
    def _locked(self, database, environment):
        central_only(self.env)
        self.env['xas.sw.broker']._check_database(database)
        if environment not in dict(ENVIRONMENTS):
            raise UserError('Ambiente inválido.')
        self.env.cr.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ['app-credits:%s:%s' % (database,environment)])
        wallet = self.search([('database','=',database),('environment','=',environment)],limit=1)
        if not wallet:
            wallet = self._create_internal({'database':database,'environment':environment})
        self.env.cr.execute('SELECT id FROM xas_app_credit_wallet WHERE id=%s FOR UPDATE',[wallet.id])
        wallet.invalidate_recordset()
        return wallet
    def _move(self, key, kind, units, reference='', actor='', company='', uuid='', tariff=None, note=''):
        self.ensure_one()
        wallet = self._locked(self.database,self.environment)
        ledger = self.env['xas.app.credit.ledger']
        prior=ledger.search([('key','=',key)],limit=1)
        if prior:
            if prior.wallet_id != wallet or prior.kind != kind or prior.units != units:
                raise UserError('La referencia ya pertenece a otro movimiento.')
            return prior
        if isinstance(units,bool) or not isinstance(units,int) or units <= 0:
            raise UserError('Indique una cantidad entera y positiva de créditos.')
        b,r,c=wallet.balance,wallet.reserved,wallet.consumed
        if kind=='credit': b+=units
        elif kind=='debit': b-=units
        elif kind=='reserve':
            if wallet.blocked: raise UserError('Los créditos están bloqueados por una revisión de pago.')
            b-=units; r+=units
        elif kind=='consume': r-=units; c+=units
        elif kind=='release': r-=units; b+=units
        else: raise UserError('Movimiento de créditos inválido.')
        if min(b,r,c)<0: raise UserError('No hay créditos disponibles suficientes para esta operación.')
        wallet._write_internal({'balance':b,'reserved':r,'consumed':c})
        entry = ledger._create_internal({'wallet_id':wallet.id,'key':key,'kind':kind,'units':units,
            'reference':reference,'actor':actor or self.env.user.display_name,'company':company,
            'uuid':uuid,'tariff_id':tariff.id if tariff else False,'note':note,
            'balance_after':b,'reserved_after':r})
        entry._post_wallet_message()
        return entry

class Ledger(models.Model):
    _name='xas.app.credit.ledger'
    _inherit='xas.sw.protected'
    _description='Historial inalterable de créditos'
    _order='id desc'
    wallet_id=fields.Many2one('xas.app.credit.wallet',required=True,ondelete='restrict',string='Bolsa')
    key=fields.Char(required=True,index=True,string='Clave única')
    kind=fields.Selection([('credit','Abono'),('debit','Ajuste de retiro'),('reserve','Reserva'),('consume','Consumo'),('release','Devolución de reserva')],required=True,string='Movimiento')
    units=fields.Integer(required=True,string='Créditos')
    tariff_id=fields.Many2one('xas.app.credit.tariff',ondelete='restrict',string='Acción')
    reference=fields.Char(string='Referencia / documento')
    actor=fields.Char(string='Usuario de origen')
    company=fields.Char(string='Empresa emisora')
    uuid=fields.Char(string='UUID')
    note=fields.Text(string='Detalle')
    balance_after=fields.Integer(string='Disponible resultante')
    reserved_after=fields.Integer(string='Reservado resultante')
    message_id = fields.Many2one('mail.message', readonly=True, copy=False, ondelete='set null', string='Nota de historial')
    _key= models.Constraint('UNIQUE(key)', 'Movimiento ya registrado.')
    _positive=models.Constraint('CHECK(units > 0)', 'La cantidad debe ser positiva.')

    def _post_wallet_message(self, historical=False):
        central_only(self.env)
        labels = dict(self._fields['kind'].selection)
        for entry in self:
            if entry.message_id:
                continue
            body = Markup('<p><strong>%s · %s créditos</strong></p><p>Referencia: %s<br/>Responsable: %s<br/>Disponible resultante: %s · Reservado resultante: %s</p><p>%s</p>') % (
                labels[entry.kind], entry.units, entry.reference or 'Sin referencia',
                entry.actor or 'Servicio TU ERP', entry.balance_after, entry.reserved_after,
                entry.note or 'Movimiento registrado en el libro de créditos.')
            if historical:
                body += Markup('<p><em>Movimiento histórico. Incorporado al chatter al habilitar el historial.</em></p>')
            message = entry.wallet_id.with_context(mail_create_nosubscribe=True, mail_post_autofollow=False, mail_post_autofollow_author_skip=True).message_post(
                body=body, message_type='comment', subtype_xmlid='mail.mt_note',
                **({'date': entry.create_date} if historical else {}))
            entry._write_internal({'message_id': message.id})

class Usage(models.Model):
    _name='xas.app.credit.use'
    _inherit='xas.sw.protected'
    _description='Operación premium con créditos'
    _order='id desc'
    wallet_id=fields.Many2one('xas.app.credit.wallet',required=True,ondelete='restrict',string='Bolsa')
    tariff_id=fields.Many2one('xas.app.credit.tariff',required=True,ondelete='restrict',string='Acción')
    reference=fields.Char(required=True,string='Documento de origen')
    units=fields.Integer(required=True,string='Costo reservado')
    actor=fields.Char(string='Usuario de origen')
    company=fields.Char(string='Empresa')
    state=fields.Selection([('reserved','Reservado'),('consumed','Consumido'),('released','Devuelto')],required=True,default='reserved',string='Estado')
    uuid=fields.Char(string='Resultado / UUID')
    quantity=fields.Integer(required=True,default=1,string='Cantidad de operaciones')
    note=fields.Text(string='Detalle de la operación',readonly=True)
    _identity=models.Constraint('UNIQUE(wallet_id, tariff_id, reference)', 'La operación ya tiene una reserva.')
    _positive=models.Constraint('CHECK(units > 0)', 'El costo debe ser positivo.')
    @api.model
    def _quote(self, database, environment, action, reference, actor='', company='', quantity=1, identity=''):
        """Private server API: quote only, never changes available/reserved/consumed."""
        return self.env['xas.app.credit.quote']._request(database, environment, action, reference, actor, company, quantity, identity)

    @api.model
    def _reserve_confirmed(self, database, environment, action, reference, token, actor='', company='', confirmation_reference=None, identity='', note=''):
        wallet = self.env['xas.app.credit.wallet']._locked(database, environment)
        quote = self.env['xas.app.credit.quote'].search([('token', '=', token)], limit=1)
        tariff = self.env['xas.app.credit.tariff'].search([('code', '=', action)], limit=1)
        prior = self.search([('wallet_id', '=', wallet.id), ('tariff_id', '=', tariff.id), ('reference', '=', reference)], limit=1)
        if prior:
            if not quote or quote.use_id != prior or prior.state == 'released':
                raise UserError('La referencia ya fue utilizada; revise la operación original.')
            return prior
        if not quote or not tariff or not quote._matches(database, environment, action, confirmation_reference or reference, tariff.units * quote.quantity, identity):
            raise UserError('La confirmación no es válida o el costo cambió. Solicite una nueva cotización.')
        use = self._reserve(database, environment, action, reference, actor, company, quantity=quote.quantity, note=note)
        quote._write_internal({'used': True, 'use_id': use.id})
        return use

    @api.model
    def _reserve(self,database,environment,action,reference,actor='',company='',quantity=1,note=''):
        wallet=self.env['xas.app.credit.wallet']._locked(database,environment)
        tariff=self.env['xas.app.credit.tariff'].search([('code','=',action)],limit=1)
        if not tariff: raise UserError('La tarifa de esta funcionalidad no está disponible.')
        prior=self.search([('wallet_id','=',wallet.id),('tariff_id','=',tariff.id),('reference','=',reference)],limit=1)
        if prior:
            if prior.state=='released': raise UserError('Esta reserva fue devuelta; use una nueva referencia.')
            return prior
        if isinstance(quantity,bool) or not isinstance(quantity,int) or quantity<1:
            raise UserError('La cantidad de operaciones debe ser un entero positivo.')
        detail=('%s · %s operación(es) a %s crédito(s) por operación. Referencia: %s.' % (tariff.name,quantity,tariff.units,reference)) + (' '+note if note else '')
        use=self._create_internal({'wallet_id' :wallet.id,'tariff_id':tariff.id,'reference':reference,'units':tariff.units*quantity,'quantity':quantity,'note':detail,'actor':actor,'company':company})
        wallet._move('app-reserve:%s'%use.id,'reserve',use.units,reference,actor,company,tariff=tariff,note='Reserva: '+detail+' Se reduce el disponible y se aumenta el reservado; aún no se considera gasto.')
        return use
    def _consume(self,result=''):
        return self._settle('consume',result)
    def _release(self,reason=''):
        if not reason:raise UserError('Indique la evidencia de rechazo o no ejecución para devolver la reserva.')
        return self._settle('release',note=reason)
    def _settle(self,kind,uuid='',note=''):
        self.ensure_one()
        wallet=self.env['xas.app.credit.wallet']._locked(self.wallet_id.database,self.wallet_id.environment)
        self.invalidate_recordset()
        desired={'consume':'consumed','release':'released'}[kind]
        if self.state==desired:return
        if self.state!='reserved':raise UserError('Esta operación ya fue resuelta.')
        wallet._move('app-%s:%s'%(kind,self.id),kind,self.units,self.reference,self.actor,self.company,uuid,self.tariff_id,note=('Consumo confirmado: ' if kind=='consume' else 'Devolución de reserva: ')+(note or self.note or self.tariff_id.name)+(' Se reduce el reservado y aumenta el consumido.' if kind=='consume' else ' Se reduce el reservado y se devuelve al disponible.'))
        self._write_internal({'state':desired,'uuid':uuid})

class Adjustment(models.TransientModel):
    _name='xas.app.credit.adjustment'
    _description='Ajuste auditado de créditos'
    wallet_id=fields.Many2one('xas.app.credit.wallet',required=True,string='Bolsa')
    kind=fields.Selection([('credit','Abonar'),('debit','Retirar disponibles')],required=True,default='credit',string='Ajuste')
    units=fields.Integer(required=True,string='Créditos')
    reason=fields.Text(required=True,string='Motivo')
    def action_post(self):
        self.ensure_one();central_only(self.env)
        if not self.env.user.has_group('base.group_system'):raise AccessError('Sólo administración puede ajustar créditos.')
        if len((self.reason or '').strip())<10:raise UserError('Describa el motivo del ajuste (mínimo 10 caracteres).')
        self.wallet_id._move('app-adjust:%s'%self.id,self.kind,self.units,actor=self.env.user.display_name,note=self.reason)
        return {'type':'ir.actions.act_window_close'}
