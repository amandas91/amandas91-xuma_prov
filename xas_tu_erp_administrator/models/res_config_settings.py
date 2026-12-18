# -*- coding: utf-8 -*-

import logging
import re
from urllib.parse import urlparse

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import ValidationError
from odoo.modules.registry import Registry


_logger = logging.getLogger(__name__)
BACKEND_ROUTE_PATTERN = re.compile(r'^[a-z][a-z0-9_-]{1,62}$')
RESERVED_BACKEND_ROUTES = {
    'odoo', 'web', 'website', 'portal', 'my', 'mail', 'pos', 'scoped_app',
}


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    xas_registration_video_url = fields.Char(
        string='Video durante la creación de la instancia',
        default='https://www.youtube.com/watch?v=7XPGU7dmZXg&list=RD7XPGU7dmZXg&start_radio=1&t=418s',
        config_parameter='xas_tu_erp_administrator.registration_video_url',
        groups='base.group_system',
        help='Enlace de YouTube que se reproduce mientras el portal prepara una base nueva.',
    )

    xas_support_access_minutes = fields.Integer(
        string='Duración del acceso de soporte (minutos)',
        default=60,
        config_parameter='xas_tu_erp_administrator.support_access_minutes',
        help='El plazo comienza con la primera conexión del técnico.',
    )
    xas_session_inactivity_minutes = fields.Integer(
        string='Tiempo de inactividad de sesión (minutos)',
        default=60,
        config_parameter='xas_tu_erp_administrator.session_inactivity_minutes',
        groups='base.group_system',
        help='Cierra las sesiones de las bases cliente después de este periodo sin actividad.',
    )
    xas_backend_route_prefix = fields.Char(
        string='Ruta del sistema',
        default='tu_erp',
        config_parameter='xas_tu_erp_administrator.backend_route_prefix',
        groups='base.group_system',
        help='Segmento que sustituye /odoo/ en las direcciones internas de todas las bases TU ERP.',
    )
    xas_mp_access_token = fields.Char(
        string='Access Token',
        config_parameter='xas_tu_erp_administrator.mp_access_token',
        password=True,
        groups='base.group_system',
    )
    xas_mp_public_key = fields.Char(
        string='Public Key',
        config_parameter='xas_tu_erp_administrator.mp_public_key',
        groups='base.group_system',
        help='Clave pública usada por el formulario seguro de tarjeta de Mercado Pago.',
    )
    xas_mp_webhook_secret = fields.Char(
        string='Firma secreta de Webhooks',
        config_parameter='xas_tu_erp_administrator.mp_webhook_secret',
        password=True,
        groups='base.group_system',
    )
    xas_mp_public_url = fields.Char(
        string='URL pública HTTPS',
        config_parameter='xas_tu_erp_administrator.mp_public_url',
        groups='base.group_system',
    )
    xas_mp_use_sandbox = fields.Boolean(
        string='Usar Checkout de prueba',
        config_parameter='xas_tu_erp_administrator.mp_use_sandbox',
        default=True,
        groups='base.group_system',
    )
    xas_mp_test_payer_email = fields.Char(
        string='Correo del comprador de prueba',
        config_parameter='xas_tu_erp_administrator.mp_test_payer_email',
        groups='base.group_system',
        help=(
            'Cuenta Comprador de prueba de Mercado Pago usada exclusivamente para '
            'crear suscripciones cuando el ambiente de pruebas está activo.'
        ),
    )
    xas_auto_delete_inactive_databases = fields.Boolean(
        string='Eliminar automáticamente bases inactivas',
        config_parameter='xas_tu_erp_administrator.auto_delete_inactive_databases',
        default=False,
        groups='base.group_system',
    )
    xas_database_inactivity_days = fields.Integer(
        string='Días de inactividad permitidos',
        config_parameter='xas_tu_erp_administrator.database_inactivity_days',
        default=15,
        groups='base.group_system',
    )
    xas_database_warning_days = fields.Integer(
        string='Primer aviso (días antes)',
        config_parameter='xas_tu_erp_administrator.database_warning_days',
        default=3,
        groups='base.group_system',
    )
    xas_database_final_warning_days = fields.Integer(
        string='Aviso final (días antes)',
        config_parameter='xas_tu_erp_administrator.database_final_warning_days',
        default=1,
        groups='base.group_system',
    )
    xas_database_mail_server_id = fields.Many2one(
        'ir.mail_server',
        string='Servidor de correo saliente',
        domain=[('active', '=', True)],
        groups='base.group_system',
        help='Servidor SMTP que utilizarán exclusivamente estos avisos.',
    )

    @api.model
    def get_values(self):
        values = super().get_values()
        server_id = self.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.database_mail_server_id',
        )
        server = self.env['ir.mail_server'].sudo().browse(
            int(server_id) if server_id and server_id.isdigit() else 0,
        ).exists()
        values['xas_database_mail_server_id'] = server.id
        return values

    def set_values(self):
        route_prefix = (self.xas_backend_route_prefix or 'tu_erp').strip().strip('/').lower()
        self.xas_backend_route_prefix = route_prefix
        super().set_values()
        self.env['ir.config_parameter'].sudo().set_param(
            'xas_tu_erp_administrator.database_mail_server_id',
            self.xas_database_mail_server_id.id or False,
        )
        instances = self.env['xas.tuerp.customer.instance'].sudo().search([
            ('active', '=', True),
            ('state', 'in', ('active', 'suspended')),
        ])
        available_instances = self.env['xas.tuerp.customer.instance']
        unavailable = []
        for instance in instances:
            try:
                with Registry(instance.xas_database_name).cursor() as cursor:
                    target_env = api.Environment(cursor, SUPERUSER_ID, {})
                    module = target_env['ir.module.module'].sudo().search([
                        ('name', '=', 'xas_tu_erp_base'),
                        ('state', '=', 'installed'),
                    ], limit=1)
                    if module:
                        available_instances |= instance
            except Exception as error:
                unavailable.append(instance.xas_database_name)
                _logger.exception(
                    'No fue posible validar la ruta del sistema en la base %s.',
                    instance.xas_database_name,
                )
        if unavailable:
            raise ValidationError(
                'No fue posible validar la configuración en estas bases: %s.'
                % ', '.join(unavailable)
            )
        for instance in available_instances:
            instance._sync_backend_route_prefix(route_prefix)

    @api.constrains('xas_support_access_minutes')
    def _check_xas_support_access_minutes(self):
        for settings in self:
            if settings.xas_support_access_minutes <= 0:
                raise ValidationError('La duración del acceso de soporte debe ser mayor que cero.')

    @api.constrains('xas_session_inactivity_minutes')
    def _check_xas_session_inactivity_minutes(self):
        for settings in self:
            if settings.xas_session_inactivity_minutes <= 0:
                raise ValidationError('El tiempo de inactividad de sesión debe ser mayor que cero.')

    @api.constrains('xas_backend_route_prefix')
    def _check_xas_backend_route_prefix(self):
        for settings in self:
            route_prefix = (settings.xas_backend_route_prefix or '').strip().strip('/').lower()
            if (
                not BACKEND_ROUTE_PATTERN.fullmatch(route_prefix)
                or route_prefix in RESERVED_BACKEND_ROUTES
            ):
                raise ValidationError(
                    'La ruta debe contener entre 2 y 63 caracteres, iniciar con una letra '
                    'y usar solamente letras minúsculas, números, guion o guion bajo.'
                )

    @api.constrains('xas_mp_public_url')
    def _check_xas_mp_public_url(self):
        for settings in self:
            if settings.xas_mp_public_url and not settings.xas_mp_public_url.startswith('https://'):
                raise ValidationError('La URL pública de Mercado Pago debe iniciar con https://.')

    @api.constrains('xas_registration_video_url')
    def _check_xas_registration_video_url(self):
        """Impide enviar al portal una URL que no pertenezca a YouTube."""
        allowed_hosts = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be', 'www.youtu.be'}
        for settings in self:
            if not settings.xas_registration_video_url:
                continue
            parsed_url = urlparse(settings.xas_registration_video_url.strip())
            if parsed_url.scheme != 'https' or parsed_url.hostname not in allowed_hosts:
                raise ValidationError('El video de creación debe ser un enlace HTTPS válido de YouTube.')

    @api.constrains(
        'xas_database_inactivity_days',
        'xas_database_warning_days',
        'xas_database_final_warning_days',
    )
    def _check_xas_database_deletion_policy(self):
        for settings in self:
            inactivity_days = settings.xas_database_inactivity_days
            warning_days = settings.xas_database_warning_days
            final_warning_days = settings.xas_database_final_warning_days
            if inactivity_days <= 0:
                raise ValidationError('Los días de inactividad deben ser mayores que cero.')
            if warning_days <= 0 or final_warning_days <= 0:
                raise ValidationError('Los avisos deben programarse al menos un día antes.')
            if warning_days >= inactivity_days:
                raise ValidationError('El primer aviso debe ser menor al plazo de inactividad.')
            if final_warning_days >= warning_days:
                raise ValidationError('El aviso final debe ocurrir después del primer aviso.')
