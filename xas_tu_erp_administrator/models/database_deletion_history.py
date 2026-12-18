# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

from odoo import api, fields, models
from odoo.exceptions import UserError


class TuErpDatabaseDeletionHistory(models.Model):
    """Conserva una fotografía inmutable de cada cuenta y base eliminada."""

    _name = 'xas.tuerp.database.deletion.history'
    _description = 'Historial de eliminación de bases TU ERP'
    _rec_name = 'xas_database_name'
    _order = 'xas_deleted_at desc, id desc'

    xas_original_instance_id = fields.Integer(string='ID original', readonly=True, index=True)
    xas_business_name = fields.Char(string='Nombre del negocio', readonly=True, index=True)
    xas_login = fields.Char(string='Usuario', readonly=True, index=True)
    xas_email = fields.Char(string='Correo', readonly=True, index=True)
    xas_database_name = fields.Char(string='Base de datos', readonly=True, index=True)
    xas_access_url = fields.Char(string='URL de acceso', readonly=True)
    xas_platform_version = fields.Char(string='Versión', readonly=True)
    xas_previous_state = fields.Char(string='Estado anterior', readonly=True)
    xas_previous_subscription_state = fields.Char(string='Suscripción anterior', readonly=True)
    xas_plan_name = fields.Char(string='Plan', readonly=True)
    xas_plan_code = fields.Char(string='Código del plan', readonly=True)
    xas_subscription_start = fields.Date(string='Inicio de suscripción', readonly=True)
    xas_subscription_end = fields.Date(string='Fin de suscripción', readonly=True)
    xas_trial_end = fields.Date(string='Fin de prueba', readonly=True)
    xas_last_login_at = fields.Datetime(string='Último acceso', readonly=True)
    xas_login_count = fields.Integer(string='Cantidad de accesos', readonly=True)
    xas_account_created_at = fields.Datetime(string='Cuenta creada el', readonly=True)
    xas_original_notes = fields.Text(string='Notas originales', readonly=True)
    xas_deleted_at = fields.Datetime(
        string='Eliminada el', required=True, readonly=True, index=True,
        default=fields.Datetime.now,
    )
    xas_deleted_by_id = fields.Many2one(
        'res.users', string='Eliminada por', required=True, readonly=True,
        ondelete='restrict',
    )
    xas_deletion_type = fields.Selection(
        [('manual', 'Manual'), ('automatic_expiration', 'Caducidad automática')],
        string='Origen', required=True, readonly=True, default='manual', index=True,
    )
    xas_deletion_reason = fields.Char(string='Motivo', readonly=True)
    xas_deletion_reason_id = fields.Many2one(
        'xas.tuerp.database.deletion.reason', string='Motivo catalogado',
        readonly=True, ondelete='restrict',
    )
    xas_deletion_details = fields.Text(string='Detalles del motivo', readonly=True)
    xas_deletion_result = fields.Selection(
        [('pending', 'Pendiente'), ('deleted', 'Eliminada'), ('failed', 'Fallida')],
        string='Resultado', required=True,
        readonly=True, default='deleted',
    )
    xas_deletion_notice_sent_at = fields.Datetime(
        string='Aviso de eliminación enviado', readonly=True,
    )
    xas_support_request_ids = fields.Many2many(
        'xas.tuerp.support.request',
        'xas_tuerp_deletion_history_support_rel',
        'xas_history_id', 'xas_support_request_id',
        string='Soportes relacionados', readonly=True, copy=False,
    )
    xas_support_request_count = fields.Integer(
        string='Soportes', compute='_compute_support_request_count',
    )

    @api.depends('xas_support_request_ids')
    def _compute_support_request_count(self):
        for history in self:
            history.xas_support_request_count = len(history.xas_support_request_ids)

    def action_view_support_requests(self):
        """Abre los soportes conservados junto con la eliminación."""
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id(
            'xas_tu_erp_administrator.action_xas_tuerp_support_request'
        )
        action['domain'] = [('id', 'in', self.xas_support_request_ids.ids)]
        action['context'] = {'create': False}
        return action

    def write(self, values):
        if self.env.context.get('xas_allow_history_finalize'):
            return super().write(values)
        raise UserError('El historial de eliminación es inmutable y no puede modificarse.')

    def unlink(self):
        raise UserError('El historial de eliminación es permanente y no puede borrarse.')
