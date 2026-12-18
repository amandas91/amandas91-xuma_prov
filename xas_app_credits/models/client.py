import secrets
from markupsafe import Markup
from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError
from odoo.modules.registry import Registry

class Client(models.TransientModel):
    _name='xas.app.credit.client'
    _description='Mis créditos de aplicaciones'
    environment=fields.Char(readonly=True,string='Ambiente')
    balance=fields.Integer(readonly=True,string='Disponibles',help='Créditos para nuevas operaciones: abonos acreditados menos consumidos, reservas pendientes y ajustes de retiro.')
    reserved=fields.Integer(readonly=True,string='Reservados',help='Suma de reservas pendientes de consumir o devolver. Estos créditos ya están descontados del disponible.')
    consumed=fields.Integer(readonly=True,string='Consumidos',help='Suma de los créditos utilizados de forma definitiva en operaciones confirmadas. No incluye reservas pendientes.')
    has_packages=fields.Boolean(readonly=True)
    blocked=fields.Boolean(readonly=True,string='Revisión de pago')
    fallback=fields.Boolean(string='Usar créditos al agotar mis timbres')
    stamp_units=fields.Integer(readonly=True,string='Créditos por CFDI')
    history=fields.Html(readonly=True,string='Últimos movimientos',sanitize=True)
    orders_html=fields.Html(readonly=True,string='Compras de créditos',sanitize=True)
    actions_html=fields.Html(readonly=True,string='Costos por aplicación',sanitize=True)
    package_cards=fields.Json(readonly=True)
    package=fields.Selection(selection='_packages',string='Paquete de créditos')
    @api.model
    def _check_client_database(self):
        central = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        if self.env.cr.dbname == central:
            raise AccessError('La compra de créditos sólo está disponible en las bases de clientes. Utilice Administración TU ERP > Créditos para la gestión central.')

    def _call(self,operation,**kwargs):
        self._check_client_database()
        if self.env.user.share or not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo el administrador de su base puede gestionar los créditos.')
        central_db=self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db','ADMIN_TU_ERP')
        database=self.env.cr.dbname
        with Registry(central_db).cursor() as cr:
            central=api.Environment(cr,SUPERUSER_ID,{})
            if 'xas.app.credit.wallet' not in central:raise UserError('El servicio central de créditos aún no está instalado.')
            broker=central['xas.sw.broker'].with_context(xas_sw_force_test=self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.demo_mode','False')=='True')
            broker._check_database(database)
            environment=broker._environment()
            packages=central['xas.app.credit.package'].search([])
            if environment=='production':packages=packages.filtered(lambda p:not p.demo)
            if operation=='packages':return [(str(p.id),'%s · %s créditos · $%.2f MXN'%(p.name,p.units,p.price)) for p in packages]
            if operation=='snapshot':
                wallet=central['xas.app.credit.wallet'].search([('database','=',database),('environment','=',environment)],limit=1)
                tariff=central['xas.app.credit.tariff'].search([('code','=','cfdi.stamp')],limit=1)
                labels=dict(central['xas.app.credit.ledger']._fields['kind'].selection)
                rows=central['xas.app.credit.ledger'].search([('wallet_id','=',wallet.id)],limit=50) if wallet else central['xas.app.credit.ledger']
                data={'environment':'Pruebas' if environment=='test' else 'Producción','balance':wallet.balance if wallet else 0,
                    'reserved':wallet.reserved if wallet else 0,'consumed':wallet.consumed if wallet else 0,
                    'blocked':wallet.blocked if wallet else False,'fallback':wallet.stamp_fallback if wallet else False,
                    'stamp_units':tariff.units if tariff else 0,'has_packages':bool(packages)}
                baseline = (packages[0].price / packages[0].units) if packages else 0
                data['package_cards'] = {str(p.id): {'name': p.name, 'units': p.units,
                    'price': p.price, 'per_credit': round(p.price / p.units, 4),
                    'saving': max(0, int(round((1 - (p.price / p.units) / baseline) * 100))) if baseline else 0}
                    for p in packages}
                data['history']=Markup('<div class="table-responsive"><table class="table table-sm"><thead><tr><th>Fecha UTC</th><th>Movimiento</th><th>Acción</th><th>Créditos</th><th>Disponible</th><th>Referencia</th><th>Usuario</th><th>Notas</th></tr></thead><tbody>%s</tbody></table></div>')%Markup('').join(
                    Markup('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>')%(str(r.create_date),labels[r.kind],r.tariff_id.name or '—',r.units,r.balance_after,r.reference or '—',r.actor or '—',r.note or '—') for r in rows)
                purchases=central['xas.app.credit.order'].search([('wallet_id','=',wallet.id)],limit=20) if wallet else central['xas.app.credit.order']
                states=dict(central['xas.app.credit.order']._fields['state'].selection)
                data['orders_html']=Markup('<div class="table-responsive"><table class="table table-sm"><thead><tr><th>Fecha UTC</th><th>Referencia</th><th>Créditos</th><th>MXN</th><th>Estado</th></tr></thead><tbody>%s</tbody></table></div>')%Markup('').join(Markup('<tr><td>%s</td><td>%s</td><td>%s</td><td>%.2f</td><td>%s</td></tr>')%(str(o.create_date),o.reference,o.units,o.amount,states[o.state]) for o in purchases)
                tariffs=central['xas.app.credit.tariff'].search([])
                data['actions_html']=Markup('<ul>%s</ul>')%Markup('').join(Markup('<li><strong>%s</strong> · %s · %s créditos por operación</li>')%(t.application,t.name,t.units) for t in tariffs)
                return data
            wallet=central['xas.app.credit.wallet']._locked(database,environment)
            if operation=='configure':
                tariff=central['xas.app.credit.tariff'].search([('code','=','cfdi.stamp')],limit=1)
                if kwargs['enabled'] and (not tariff or tariff.units!=kwargs['quote']):raise UserError('La tarifa cambió; actualice la pantalla antes de confirmar.')
                wallet._write_internal({'stamp_fallback':bool(kwargs['enabled']),'stamp_unit_limit':tariff.units if kwargs['enabled'] else 0})
                # Policy changes are audited separately without inventing balance movements.
                central['xas.app.credit.policy']._create_internal({'wallet_id':wallet.id,'enabled':bool(kwargs['enabled']),
                    'units':tariff.units if kwargs['enabled'] else 0,'actor':'%s (%s)'%(self.env.user.display_name,self.env.user.login)})
                result=True
            elif operation=='purchase':
                package=packages.filtered(lambda p:p.id==int(kwargs['package']))
                if not package:raise UserError('El paquete ya no está publicado para este ambiente.')
                result=central['xas.app.credit.order']._checkout(wallet,package)
            elif operation=='refresh':
                orders=central['xas.app.credit.order'].search([('wallet_id','=',wallet.id),('state','=','pending')],limit=5)
                for order in orders:order.action_reconcile()
                result=True
            else:raise AccessError('Operación no permitida.')
            cr.commit()
            return result
    @api.model
    def action_open(self):
        self._check_client_database()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo el administrador de su base puede gestionar los créditos.')
        return self.env['ir.actions.actions']._for_xml_id('xas_app_credits.action_client')

    @api.model
    def _packages(self):
        return self._call('packages') if self.env.registry.ready else []
    @api.model
    def default_get(self,names):
        vals=super().default_get(names)
        vals.update(self._call('snapshot'))
        return vals
    def _reload(self):
        self.write(self._call('snapshot'))
        return {'type':'ir.actions.act_window','name':'Mis créditos de aplicaciones','res_model':self._name,
            'views':[(False,'form')],'res_id':self.id,'target':'new'}
    def action_sync(self):
        """Read the central ledger without reloading the surrounding ERP page."""
        self.ensure_one()
        data=self._call('snapshot')
        changed=any(self[name] != value for name,value in data.items())
        if changed:self.write(data)
        return {'changed':changed}
    def action_refresh(self):
        self.ensure_one();self._call('refresh');return self._reload()
    def action_configure(self):
        self.ensure_one();self._call('configure',enabled=self.fallback,quote=self.stamp_units);return self._reload()
    def action_purchase(self):
        self.ensure_one()
        if not self.package:raise UserError('Seleccione un paquete de créditos.')
        return self._call('purchase',package=self.package)

class Policy(models.Model):
    _name='xas.app.credit.policy'
    _inherit='xas.sw.protected'
    _description='Autorización de consumo de créditos'
    _order='id desc'
    wallet_id=fields.Many2one('xas.app.credit.wallet',required=True,ondelete='restrict',string='Bolsa')
    enabled=fields.Boolean(string='Consumo habilitado')
    units=fields.Integer(string='Costo por CFDI aceptado')
    actor=fields.Char(required=True,string='Usuario que autorizó')
