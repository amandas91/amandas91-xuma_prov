"""Per-operation confirmation; explicit test funding never alters production priority."""
from uuid import uuid4
from odoo import fields, models
from odoo.exceptions import UserError
from odoo.addons.xas_sw_cfdi.models.inventory import central_only
from odoo.addons.l10n_mx_cfdi.services import pac_registry

class Stamp(models.Model):
    _inherit='xas.sw.stamp'
    xas_credit_use_id=fields.Many2one('xas.app.credit.use',ondelete='restrict',readonly=True,copy=False,string='Consumo de créditos')
    xas_credit_preflight=fields.Boolean(readonly=True,copy=False,string='Preparación previa al envío')

class Wallet(models.Model):
    _inherit='xas.sw.wallet'
    def _move(self,key,kind,quantity,reference,company='',uuid=''):
        # Only a durable stamp explicitly linked to a credit reservation can bypass
        # the package ledger. It never creates a free package timbre on rejection.
        if kind in ('consume','release') and key.startswith(kind+':'):
            suffix=key.split(':',1)[1]
            job=self.env['xas.sw.stamp'].browse(int(suffix)).exists() if suffix.isdigit() else self.env['xas.sw.stamp']
            if job and job.xas_wallet_id==self and job.xas_credit_use_id:
                if quantity!=1:raise UserError('El timbrado sólo puede liquidar una operación.')
                return job.xas_credit_use_id._settle(kind,uuid)
        return super()._move(key,kind,quantity,reference,company,uuid)
    def _remote_owed(self):
        return super()._remote_owed()+self.env['xas.sw.stamp'].search_count([
            ('xas_wallet_id','=',self.id),('xas_credit_use_id','!=',False),('xas_state','in',['sending','uncertain'])])

class Broker(models.AbstractModel):
    _inherit='xas.sw.broker'
    def _stamp(self, database, rfc, key, company, xml, sandbox, credit_token=None, package_confirmed=False, test_funding='auto'):
        if test_funding not in ('auto', 'stamps', 'credits'):
            raise UserError('Seleccione un recurso de timbrado válido.')
        if test_funding != 'auto' and sandbox is not True:
            raise UserError('La elección de recurso sólo está disponible para timbrado de prueba.')
        wallet = self._wallet(database, rfc)
        job = self.env['xas.sw.stamp'].search([('xas_wallet_id', '=', wallet.id), ('xas_key', '=', key)], limit=1)
        # Existing requests retain the original reconciliation/idempotency path.
        if job and not job.xas_rejection_confirmed:
            return super()._stamp(database, rfc, key, company, xml, sandbox)
        if sandbox != (wallet.xas_environment == 'test'):
            raise UserError('El ambiente de la solicitud no coincide con la cuenta de timbrado.')
        if wallet.xas_blocked:
            raise UserError('La bolsa de timbres requiere una revisión de pago antes de continuar.')
        if test_funding == 'stamps' and wallet.xas_balance < 1:
            raise UserError('No hay timbres de prueba disponibles. Seleccione Créditos de aplicaciones en la pestaña CFDI si desea utilizarlos y confirme su costo.')
        if wallet.xas_balance >= 1 and test_funding != 'credits':
            if package_confirmed is not True:
                return {'package_confirmation': {'key': key, 'quantity': 1, 'available': wallet.xas_balance}}
            return super()._stamp(database, rfc, key, company, xml, sandbox)
        tariff = self.env['xas.app.credit.tariff'].search([('code', '=', 'cfdi.stamp')], limit=1)
        if not tariff:
            raise UserError('La tarifa de timbrado no está disponible.')
        credits = self.env['xas.app.credit.wallet']._locked(database, wallet.xas_environment)
        if wallet.xas_blocked or credits.blocked or credits.balance < tariff.units:
            raise UserError('No hay timbres ni créditos suficientes disponibles para esta operación. Puede consultar los paquetes en Mis créditos.')
        quote = self.env['xas.app.credit.quote'].search([('token', '=', credit_token)], limit=1) if credit_token else self.env['xas.app.credit.quote']
        if not quote or not quote._valid_for(wallet, key, tariff.units):
            data = self.env['xas.app.credit.use']._quote(database, wallet.xas_environment, 'cfdi.stamp', key,
                self.env.context.get('xas_credit_actor', ''), company, identity=wallet.xas_rfc)
            data['test_funding_selected'] = test_funding == 'credits'
            return {'credit_confirmation': data}
        return super(Broker, self.with_context(xas_credit_quote=quote.id, xas_credit_key=key, xas_credit_force_test_funding=test_funding == 'credits'))._stamp(database, rfc, key, company, xml, sandbox)

    def _credit_entitlement(self,wallet):
        if self.env.context.get('xas_credit_force_test_funding') and wallet.xas_environment != 'test':
            raise UserError('La elección explícita de créditos sólo se permite en pruebas.')
        if wallet.xas_blocked:raise UserError('El saldo de timbrado está bloqueado por revisión de pago.')
        credits=self.env['xas.app.credit.wallet']._locked(wallet.xas_database,wallet.xas_environment)
        tariff=self.env['xas.app.credit.tariff'].search([('code','=','cfdi.stamp')],limit=1)
        quote = self.env['xas.app.credit.quote'].browse(self.env.context.get('xas_credit_quote', 0)).exists()
        if not tariff or not quote or not quote._valid_for(wallet, self.env.context.get('xas_credit_key'), tariff.units):
            raise UserError('Confirme el costo de créditos de esta operación antes de continuar. La autorización anterior no habilita consumos nuevos.')
        if credits.blocked or credits.balance<tariff.units:
            raise UserError('No hay créditos disponibles suficientes o la bolsa requiere una revisión de pago.')
        return credits
    def _check_stamp_entitlement(self,wallet):
        if wallet.xas_balance>=1 and not self.env.context.get('xas_credit_force_test_funding'):return super()._check_stamp_entitlement(wallet)
        self._credit_entitlement(wallet)
    def _stamp_locked(self,database,rfc,key,company,xml,sandbox):
        # A crash during remote funding is provably before PAC submission.
        wallet=self._wallet(database,rfc)
        job=self.env['xas.sw.stamp'].search([('xas_wallet_id','=',wallet.id),('xas_key','=',key)],limit=1)
        if job and job.xas_credit_preflight and job.xas_state in ('sending','uncertain'):
            job._write_internal({'xas_state':'uncertain'})
            job._release_rejected('Preparación interrumpida antes del envío al PAC. La marca durable confirma que el XML nunca fue enviado. Se devuelve exclusivamente la reserva de créditos.')
            self.env.cr.commit()
        return super()._stamp_locked(database,rfc,key,company,xml,sandbox)
    def _prepare_stamp_job(self,wallet,child,key,company,digest,seal):
        if wallet.xas_balance>=1 and not self.env.context.get('xas_credit_force_test_funding'):return super()._prepare_stamp_job(wallet,child,key,company,digest,seal)
        self._credit_entitlement(wallet)
        child._service()
        stock=self.env['xas.sw.stock']._locked(wallet.xas_environment)
        if stock.xas_available<1:raise UserError('La cuenta central no tiene inventario disponible.')
        # Recheck package balance after authentication may have committed.
        wallet.invalidate_recordset()
        if wallet.xas_balance>=1 and not self.env.context.get('xas_credit_force_test_funding'):return super()._prepare_stamp_job(wallet,child,key,company,digest,seal)
        job=self.env['xas.sw.stamp']._create_internal({'xas_key':key,'xas_wallet_id':wallet.id,
            'xas_child_account_id':child.id,'xas_digest':digest,'xas_seal':seal,'xas_company':company,
            'xas_state':'sending','xas_credit_preflight':True})
        self._credit_entitlement(wallet)
        use=self.env['xas.app.credit.use']._reserve_confirmed(wallet.xas_database,wallet.xas_environment,
            'cfdi.stamp','sw:%s'%job.id,self.env['xas.app.credit.quote'].browse(self.env.context['xas_credit_quote']).token,
            self.env.context.get('xas_credit_actor','Servicio de timbrado'),company,confirmation_reference=key,identity=wallet.xas_rfc)
        job._write_internal({'xas_credit_use_id':use.id})
        stock._change(xas_reserved=stock.xas_reserved+1)
        self.env.cr.commit()
        try:
            child._ensure_credit_stamp_balance(job)
            pac=pac_registry.build_pac(child._service())
            job._write_internal({'xas_credit_preflight':False})
            self.env.cr.commit()  # From here, uncertainty must retain credits.
            return job,pac
        except Exception:
            self.env.cr.rollback()
            job=self.env['xas.sw.stamp'].browse(job.id)
            if job.xas_credit_preflight:
                job._write_internal({'xas_state':'uncertain'})
                job._release_rejected('La preparación del saldo de la cuenta hija no terminó. El XML no fue enviado al PAC y se devuelve la reserva de créditos. Los abonos remotos inciertos se revisan por separado.')
                self.env.cr.commit()
            raise UserError('No se inició el timbrado. La reserva de créditos fue devuelta. Solicite revisar el saldo y cualquier abono pendiente de la cuenta de timbrado antes de reintentar.') from None

class Child(models.Model):
    _inherit='xas.sw.child.account'
    def _ensure_credit_stamp_balance(self,job):
        self.ensure_one();central_only(self.env)
        use=job.xas_credit_use_id
        if (job.xas_child_account_id!=self or job.xas_wallet_id!=self.xas_wallet_id
            or not use or use.state!='reserved' or use.wallet_id.database!=self.xas_wallet_id.xas_database
            or use.wallet_id.environment!=self.xas_environment or job.xas_state!='sending'):
            raise UserError('No existe una reserva de créditos válida para esta cuenta y solicitud.')
        data=self._request('GET','/management/v2/api/dealers/balance/users/'+self.xas_user_id).get('data')
        if not isinstance(data,dict) or data.get('idUser')!=self.xas_user_id or data.get('isUnlimited') is not False:
            raise UserError('No se confirmó el saldo de esta cuenta hija.')
        balance=data.get('stampsBalance')
        if isinstance(balance,bool) or not isinstance(balance,int) or balance<0:raise UserError('Saldo SW inválido.')
        if balance>0:
            self._write_internal({'xas_funding_pending':False});return
        if self.xas_funding_pending:raise UserError('Existe un abono pendiente de conciliación en SW.')
        reference='TUERP-CREDIT-%s'%uuid4()
        self._write_internal({'xas_funding_pending':True,'xas_funding_reference':reference})
        self.env.cr.commit()
        result=self._request('POST','/management/v2/api/dealers/users/'+self.xas_user_id+'/stamps',payload={'stamps':1,'comment':reference})
        if isinstance(result.get('data'),bool) or not isinstance(result.get('data'),int) or result['data']<1:
            raise UserError('No se confirmó el abono remoto. No debe repetirse sin conciliación.')
        self._write_internal({'xas_funding_pending':False});self.env.cr.commit()
