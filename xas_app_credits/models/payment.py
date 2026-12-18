import secrets
from decimal import Decimal
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.addons.xas_sw_cfdi.models.inventory import central_only
from odoo.addons.xas_sw_cfdi.models.common import preference_checkout_url, payment_matches

class Order(models.Model):
    _name='xas.app.credit.order'
    _inherit='xas.sw.protected'
    _description='Compra de créditos con Mercado Pago'
    _rec_name='reference'
    _order='id desc'
    reference=fields.Char(required=True,index=True,string='Referencia')
    wallet_id=fields.Many2one('xas.app.credit.wallet',required=True,ondelete='restrict',string='Bolsa')
    package_id=fields.Many2one('xas.app.credit.package',required=True,ondelete='restrict',string='Paquete')
    units=fields.Integer(required=True,string='Créditos comprados')
    amount=fields.Monetary(required=True,string='Importe pagado MXN')
    currency_id=fields.Many2one('res.currency',required=True)
    sandbox=fields.Boolean(string='Pago de prueba')
    collector=fields.Char(required=True,string='Vendedor MP')
    state=fields.Selection([('pending','Pendiente de pago'),('credited','Créditos acreditados'),('review','Reembolso / disputa: revisión')],default='pending',required=True,string='Estado')
    payment_id=fields.Char(index=True,string='Pago MP')
    preference_id=fields.Char(string='Preferencia MP')
    checkout_url=fields.Char(groups='base.group_system',string='Enlace de pago')
    last_checked=fields.Datetime(default='1970-01-01 00:00:00',string='Última conciliación')
    _reference=models.Constraint('UNIQUE(reference)', 'Referencia duplicada.')
    _payment=models.Constraint('UNIQUE(payment_id)', 'El pago ya pertenece a otra compra.')
    _positive=models.Constraint('CHECK(units > 0 AND amount > 0)', 'Compra inválida.')
    @api.model
    def _checkout(self,wallet,package):
        central_only(self.env)
        mp=self.env['xas.sw.order']
        _token,public,collector,sandbox=mp._configuration()
        if sandbox != (wallet.environment=='test'):raise UserError('El ambiente de pago no coincide con la bolsa.')
        if not package.active or (package.demo and not sandbox):raise UserError('Este paquete no está publicado para producción.')
        if wallet.blocked:raise UserError('La bolsa está bloqueada por una revisión de pago.')
        reference='TUERP-CREDIT-'+secrets.token_urlsafe(24)
        order=self._create_internal({'reference':reference,'wallet_id':wallet.id,'package_id':package.id,
            'units':package.units,'amount':package.price,'currency_id':package.currency_id.id,
            'collector':collector,'sandbox':sandbox})
        back=public+'/tu-erp/credits/result?reference='+reference
        payload={'items':[{'id':reference,'title':package.name,'quantity':1,'currency_id':'MXN','unit_price':float(order.amount)}],
            'external_reference':reference,'notification_url':public+'/tu-erp/credits/webhook',
            'back_urls':{s:back for s in ('success','pending','failure')},'auto_return':'approved',
            'metadata':{'xas_app_credit_order':reference}}
        response=mp._request('POST','/checkout/preferences',payload,key=reference)
        try:
            url=preference_checkout_url(response,_token,sandbox)
        except ValueError as error:
            raise UserError(str(error)) from None
        if not response.get('id'):raise UserError('Mercado Pago no confirmó la preferencia de pago.')
        order._write_internal({'preference_id':str(response['id']),'checkout_url':url})
        return {'type':'ir.actions.act_url','url':url,'target':'new'}
    @api.model
    def _reconcile(self,payment_id):
        central_only(self.env)
        if not str(payment_id).isdigit() or len(str(payment_id))>40:raise UserError('Identificador de pago inválido.')
        mp=self.env['xas.sw.order']
        payment=mp._request('GET','/v1/payments/'+str(payment_id))
        if str(payment.get('id'))!=str(payment_id):raise UserError('El pago no coincide con la consulta.')
        order=self.search([('reference','=',payment.get('external_reference') or '')],limit=1)
        if not order:return
        wallet=self.env['xas.app.credit.wallet']._locked(order.wallet_id.database,order.wallet_id.environment)
        self.env.cr.execute('SELECT id FROM xas_app_credit_order WHERE id=%s FOR UPDATE',[order.id]);order.invalidate_recordset()
        if order.payment_id and order.payment_id!=str(payment_id):return
        if str(payment.get('collector_id'))!=order.collector:raise UserError('El pago no corresponde al vendedor configurado.')
        if payment.get('status') in ('refunded','charged_back') or Decimal(str(payment.get('transaction_amount_refunded',0)))>0:
            if order.state=='credited':
                wallet._write_internal({'blocked':True});order._write_internal({'state':'review'})
            return
        verified=False
        if order.sandbox and payment.get('live_mode') is True:
            token,_public,_collector,sandbox=mp._configuration()
            if sandbox and token.startswith('APP_USR-'):
                mp._verify_seller_environment(token,order.collector,True);verified=True
        if not payment_matches(payment,order.reference,order.amount,order.sandbox,order.collector,verified_test_seller=verified):return
        if order.state!='pending':return
        if wallet.blocked:return
        wallet._move('app-payment:'+str(payment_id),'credit',order.units,order.reference,note='Compra confirmada por Mercado Pago')
        order._write_internal({'payment_id':str(payment_id),'state':'credited'})
    def action_reconcile(self):
        central_only(self.env);self.check_access('read')
        for order in self:
            if order.payment_id:self._reconcile(order.payment_id)
            else:
                result=self.env['xas.sw.order']._request('GET','/v1/payments/search?external_reference='+order.reference)
                for payment in result.get('results',[])[:10]:self._reconcile(str(payment['id']))
        return True
    @api.model
    def _cron_reconcile(self):
        central=self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db','ADMIN_TU_ERP')
        if self.env.cr.dbname!=central:return
        # Recheck paid orders too: refunds and disputes may arrive after approval.
        for order in self.search([('state','in',['pending','credited'])],order='last_checked,id',limit=20):
            try:
                with self.env.cr.savepoint():order.action_reconcile()
            except UserError:pass
            order._write_internal({'last_checked':fields.Datetime.now()})
