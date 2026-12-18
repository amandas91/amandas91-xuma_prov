from odoo import fields, models
from odoo.addons.xas_sw_cfdi.models.inventory import central_only
class Instance(models.Model):
    _inherit='xas.tuerp.customer.instance'
    app_credit_balance=fields.Integer(compute='_credit_balance',string='Créditos disponibles')
    def _credit_balance(self):
        central_only(self.env)
        environment=self.env['xas.sw.broker']._environment()
        for rec in self:
            wallet=self.env['xas.app.credit.wallet'].search([('database','=',rec.xas_database_name),('environment','=',environment)],limit=1)
            rec.app_credit_balance=wallet.balance if wallet else 0
    def action_app_credits(self):
        self.ensure_one();central_only(self.env);self.check_access('read')
        # Make an empty wallet visible without granting credits or enabling consumption.
        environment=self.env['xas.sw.broker']._environment()
        wallet=self.env['xas.app.credit.wallet']._locked(self.xas_database_name,environment)
        return {'type':'ir.actions.act_window','name':'Créditos de %s'%self.xas_business_name,
            'res_model':'xas.app.credit.wallet','views':[(False,'form')],'res_id':wallet.id}
