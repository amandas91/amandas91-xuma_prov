# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
from odoo import models, fields, api
from odoo.exceptions import UserError
import logging

from odoo.addons.xas_tu_erp_base.branding import get_brand_name

_logger = logging.getLogger(__name__)

class ResUsers(models.Model):
    _inherit = 'res.users'

    # Preferencias: "In Odoo" / "En Odoo" → marca de producto
    notification_type = fields.Selection(
        selection_add=[
            ('inbox', 'TU ERP'),
        ],
        ondelete={'inbox': 'set default'},
        help="Cómo recibir notificaciones del chatter:\n"
             "- Por correos: se envían a tu correo electrónico\n"
             "- En la app: aparecen en la bandeja de entrada",
    )

    xas_last_login_date = fields.Datetime(string='Último Login', copy=False)
    xas_is_logged_in = fields.Boolean(string='Conectado', default=False, copy=False)
    xas_auto_renewal_active = fields.Boolean(
        string='Renovación automática activa', compute='_compute_xas_subscription_preferences',
    )
    xas_subscription_end = fields.Date(
        string='Plan vigente hasta', compute='_compute_xas_subscription_preferences',
    )

    def _compute_xas_subscription_preferences(self):
        plan = self.env['xas.user.connection'].get_current_plan()
        for user in self:
            user.xas_auto_renewal_active = bool(plan.get('auto_renew'))
            user.xas_subscription_end = plan.get('subscription_end') or False

    def action_open_subscription_cancel_wizard(self):
        self.ensure_one()
        if self.id != self.env.user.id:
            raise UserError('Sólo puedes administrar la renovación de tu propia cuenta.')
        if not self.env['xas.user.connection'].get_current_plan().get('auto_renew'):
            raise UserError('Tu renovación automática ya está desactivada.')
        confirmation = self.env['xas.tuerp.subscription.cancel.wizard'].create({})
        return {
            'type': 'ir.actions.act_window',
            'name': 'Desactivar renovación automática',
            'res_model': 'xas.tuerp.subscription.cancel.wizard',
            'res_id': confirmation.id,
            'view_mode': 'form',
            'target': 'new',
        }
        
    # Relación con el histórico de conexiones
    xas_connection_history_ids = fields.One2many(
        'xas.user.connection',
        'xas_user_id',
        string='Historial de Conexiones'
    )
    
    xas_connection_count = fields.Integer(
        string='Total de Conexiones',
        compute='_compute_xas_connection_count',
        store=False
    )

    @api.model
    def _tuerp_rename_notification_inbox_label(self):
        """Fuerza la etiqueta de notification_type/inbox a la marca vigente."""
        brand = get_brand_name(self.env)
        Selection = self.env['ir.model.fields.selection'].sudo()
        selections = Selection.search([
            ('field_id.model', '=', 'res.users'),
            ('field_id.name', '=', 'notification_type'),
            ('value', '=', 'inbox'),
        ])
        for sel in selections:
            if sel.name != brand:
                sel.name = brand
            for lang_code in self.env['res.lang'].sudo().search([]).mapped('code'):
                try:
                    sel.with_context(lang=lang_code).write({'name': brand})
                except Exception:
                    _logger.debug("No se pudo traducir selection inbox a %s", lang_code)
    
    @api.depends('xas_connection_history_ids')
    def _compute_xas_connection_count(self):
        for user in self:
            user.xas_connection_count = len(user.xas_connection_history_ids)

    def action_open_initial_config_wizard(self):
        """Abre voluntariamente el asistente sin reactivar su inicio automático."""
        self.ensure_one()
        wizard = self.env['initial.config.wizard'].create({
            'company_name': self.env.company.name,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': 'Configuración inicial',
            'res_model': 'initial.config.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }
    
    def _update_last_login(self):
        """Override para registrar el último login y crear conexión"""
        try:
            # Llamar al método original
            super(ResUsers, self)._update_last_login()
            
            # Crear registro de conexión
            if self.id:
                # Obtener dirección IP
                ip_address = None
                try:
                    from odoo.http import request
                    if request and hasattr(request, 'httprequest'):
                        ip_address = request.httprequest.remote_addr
                except:
                    pass
                
                # Crear registro de conexión
                connection_model = self.env['xas.user.connection'].sudo()
                connection_model.create({
                    'xas_user_id': self.id,
                    'xas_ip_address': ip_address,
                    'xas_is_active': True,
                    'xas_db_name': self.env.cr.dbname
                })
                
                # Actualizar campos del usuario
                self.write({
                    'xas_last_login_date': fields.Datetime.now(),
                    'xas_is_logged_in': True
                })
                
                _logger.info(f"Login registrado para usuario {self.id}")
                
        except Exception as e:
            _logger.error(f"Error registrando login: {str(e)}")
    
    def logout(self):
        """Registrar logout"""
        try:
            # Buscar y marcar como inactiva la última conexión activa
            if self.id:
                connection_model = self.env['xas.user.connection'].sudo()
                active_connection = connection_model.search([
                    ('xas_user_id', '=', self.id),
                    ('xas_is_active', '=', True)
                ], order='xas_connection_date desc', limit=1)
                
                if active_connection:
                    active_connection.write({'xas_is_active': False})
                
                # Actualizar estado del usuario
                self.write({'xas_is_logged_in': False})
                _logger.info(f"Logout registrado para usuario {self.id}")
                
        except Exception as e:
            _logger.error(f"Error registrando logout: {str(e)}")
        
        # Llamar al método original si existe
        return super(ResUsers, self).logout() if hasattr(super(ResUsers, self), 'logout') else None
