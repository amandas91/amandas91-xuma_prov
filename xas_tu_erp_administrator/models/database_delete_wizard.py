# -*- coding: utf-8 -*-
import logging

from odoo import fields, models
from odoo.exceptions import UserError, ValidationError

from .database_management import drop_managed_database, managed_database_exists


_logger = logging.getLogger(__name__)


class DatabaseDeleteWizard(models.TransientModel):
    _name = 'xas.tuerp.database.delete.wizard'
    _description = 'Confirmar eliminación de base TU ERP'

    xas_instance_id = fields.Many2one(
        'xas.tuerp.customer.instance', string='Cuenta e instancia', required=True, readonly=True,
    )
    xas_database_name = fields.Char(
        related='xas_instance_id.xas_database_name', string='Base de datos', readonly=True,
    )
    xas_database_creation_status = fields.Selection(
        related='xas_instance_id.xas_database_creation_status',
        string='Estado de la base',
        readonly=True,
    )
    xas_confirmation = fields.Char(
        string='Confirmación', required=True,
        help='Escribe exactamente el nombre de la base para confirmar.',
    )
    xas_deletion_reason_id = fields.Many2one(
        'xas.tuerp.database.deletion.reason', string='Motivo de eliminación',
        required=True, ondelete='restrict',
    )
    xas_deletion_details = fields.Text(string='Detalles del motivo')

    def action_delete_database(self):
        """Solicita el borrado remoto y libera el registro central tras una confirmación exitosa."""
        self.ensure_one()
        self.xas_instance_id._check_service_access()
        instance = self.xas_instance_id.exists()
        if not instance:
            raise ValidationError('La cuenta ya no existe.')
        if (self.xas_confirmation or '').strip() != instance.xas_database_name:
            raise ValidationError('El nombre capturado no coincide con la base de datos.')

        database_name = instance.xas_database_name
        login = instance.xas_login
        database_exists = managed_database_exists(self.env.cr, database_name)
        if database_name == self.env.cr.dbname:
            raise ValidationError('No se puede eliminar la base administrativa actual.')

        # La fotografía histórica se crea en la misma transacción. Si el servidor
        # rechaza el borrado, la excepción revierte tanto el historial como la baja.
        history = self.env['xas.tuerp.database.deletion.history'].sudo().create({
            'xas_original_instance_id': instance.id,
            'xas_business_name': instance.xas_business_name,
            'xas_login': instance.xas_login,
            'xas_email': instance.xas_email,
            'xas_database_name': instance.xas_database_name,
            'xas_access_url': instance.xas_access_url,
            'xas_platform_version': instance.xas_platform_version,
            'xas_previous_state': instance.state,
            'xas_previous_subscription_state': instance.xas_subscription_state,
            'xas_plan_name': instance.xas_plan_id.name,
            'xas_plan_code': instance.xas_plan_id.xas_code,
            'xas_subscription_start': instance.xas_subscription_start,
            'xas_subscription_end': instance.xas_subscription_end,
            'xas_trial_end': instance.xas_trial_end,
            'xas_last_login_at': instance.xas_last_login_at,
            'xas_login_count': instance.xas_login_count,
            'xas_account_created_at': instance.create_date,
            'xas_original_notes': instance.xas_notes,
            'xas_deleted_at': fields.Datetime.now(),
            'xas_deleted_by_id': self.env.user.id,
            'xas_deletion_reason_id': self.xas_deletion_reason_id.id,
            'xas_deletion_reason': self.xas_deletion_reason_id.name,
            'xas_deletion_details': self.xas_deletion_details,
            'xas_deletion_result': 'deleted',
            'xas_support_request_ids': [(6, 0, instance.xas_support_request_ids.ids)],
        })

        # El registro central se elimina en la transacción actual. Si el servidor rechaza el
        # borrado de la base destino, la excepción revierte también esta liberación.
        instance.unlink()
        if database_exists:
            try:
                drop_managed_database(database_name)
            except Exception as error:
                _logger.exception('El servidor TU ERP no pudo eliminar la base %s.', database_name)
                raise UserError('El servidor TU ERP no pudo eliminar la base: %s' % error) from error

        _logger.warning(
            'Base TU ERP eliminada y cuenta central liberada: %s (%s), por %s. Historial: %s',
            login, database_name, self.env.user.login, history.id,
        )
        instances_action = self.env['ir.actions.actions']._for_xml_id(
            'xas_tu_erp_administrator.action_xas_tuerp_customer_instance'
        )
        kanban_view = self.env.ref(
            'xas_tu_erp_administrator.view_xas_tuerp_customer_instance_kanban'
        )
        instances_action.update({
            'view_mode': 'kanban,list,form',
            'views': [(kanban_view.id, 'kanban'), (False, 'list'), (False, 'form')],
        })
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Base eliminada' if database_exists else 'Registro eliminado',
                'message': (
                    'La base %s fue eliminada y quedó registrada en el historial #%s.'
                    if database_exists
                    else 'La base aún no existía; se eliminó el registro administrativo y quedó registrado en el historial #%s.'
                ) % ((database_name, history.id) if database_exists else history.id),
                'type': 'success',
                'sticky': False,
                'next': instances_action,
            },
        }
