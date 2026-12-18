from odoo import api, fields, models
from odoo.exceptions import UserError


class Settings(models.TransientModel):
    _inherit = 'res.config.settings'
    xas_sw_is_central = fields.Boolean(compute='_compute_sw_is_central')

    def _compute_sw_is_central(self):
        configured = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        for settings in self:
            settings.xas_sw_is_central = self.env.cr.dbname == configured

    xas_sw_test_reorder_point = fields.Integer(string='Punto de reorden · pruebas', config_parameter='xas_sw_cfdi.test.reorder_point')
    xas_sw_production_reorder_point = fields.Integer(string='Punto de reorden · producción', config_parameter='xas_sw_cfdi.production.reorder_point')

    xas_sw_enabled = fields.Boolean(string='Usar timbres centrales TU ERP', config_parameter='xas_sw_cfdi.enabled')
    xas_sw_central_db = fields.Char(string='Base administradora de timbres', default='ADMIN_TU_ERP', config_parameter='xas_sw_cfdi.central_db')
    xas_sw_environment = fields.Selection([('test', 'Pruebas'), ('production', 'Producción')],
        string='Ambiente central', default='test', config_parameter='xas_sw_cfdi.environment')
    xas_sw_test_token = fields.Char(string='Token administrador SW · pruebas', config_parameter='xas_sw_cfdi.test.token', groups='base.group_system')
    xas_sw_production_token = fields.Char(string='Token administrador SW · producción', config_parameter='xas_sw_cfdi.production.token', groups='base.group_system')
    xas_sw_child_mailbox = fields.Char(string='Buzón para cuentas hijas SW', config_parameter='xas_sw_cfdi.child_mailbox', groups='base.group_system',
        help='Buzón real que acepte alias con +. Se genera un usuario estable por base, RFC y ambiente, sin compartir credenciales entre clientes.')
    xas_sw_mp_collector = fields.Char(string='ID vendedor Mercado Pago', config_parameter='xas_sw_cfdi.mp_collector')
    xas_sw_test_webhook_secret = fields.Char(string='Firma Webhook MP · pruebas',
        config_parameter='xas_sw_cfdi.test.mp_webhook_secret', groups='base.group_system')
    xas_sw_production_webhook_secret = fields.Char(string='Firma Webhook MP · producción',
        config_parameter='xas_sw_cfdi.production.mp_webhook_secret', groups='base.group_system')

    @api.constrains('xas_sw_test_reorder_point', 'xas_sw_production_reorder_point')
    def _check_reorder_points(self):
        if any(s.xas_sw_test_reorder_point < 0 or s.xas_sw_production_reorder_point < 0 for s in self):
            raise UserError('El punto de reorden no puede ser negativo.')


class Reconcile(models.TransientModel):
    _name = 'xas.sw.reconcile.wizard'
    _description = 'Conciliar XML timbrado en SW'
    xas_error_detail = fields.Text(related='xas_stamp_id.xas_error', string='Motivo y cómo corregirlo', readonly=True)
    xas_stamp_id = fields.Many2one('xas.sw.stamp', string='Solicitud pendiente', required=True,
        domain=[('xas_state', 'in', ['sending', 'uncertain'])])
    xas_uuid = fields.Char(string='UUID confirmado en SW')
    xas_resolution = fields.Selection([('recover', 'Recuperar un CFDI timbrado'),
        ('release', 'Confirmar rechazo y liberar reserva')], default='recover', required=True, string='Resolución')
    xas_no_stamp_confirmed = fields.Boolean(string='Verifiqué que SW rechazó esta solicitud y no generó un CFDI')
    xas_evidence = fields.Text(string='Evidencia y referencia de verificación',
        help='Registra el rechazo explícito del PAC o la confirmación de soporte. La ausencia en una búsqueda o un timeout no demuestran un rechazo.')

    def action_recover(self):
        self.ensure_one()
        if self.xas_resolution == 'release':
            if not self.xas_no_stamp_confirmed:
                raise UserError('Confirma primero que verificaste el rechazo sin timbrado en SW.')
            self.xas_stamp_id._release_rejected(self.xas_evidence)
            return {'type': 'ir.actions.client', 'tag': 'reload'}
        return self.xas_stamp_id._recover_uuid(self.xas_uuid)
