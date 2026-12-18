# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

from datetime import timedelta
import hashlib
import secrets
from urllib.parse import urlencode

from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import ValidationError
from odoo.modules.registry import Registry

from .customer_instance import _instance_base_url


class InstanceUserWizard(models.TransientModel):
    _name = 'xas.tuerp.instance.user.wizard'
    _description = 'Seleccionar usuario de instancia'

    xas_instance_id = fields.Many2one(
        'xas.tuerp.customer.instance', string='Instancia', required=True, readonly=True,
    )
    xas_support_request_id = fields.Many2one(
        'xas.tuerp.support.request', string='Solicitud de soporte', required=True, readonly=True,
    )
    xas_user_option_id = fields.Many2one(
        'xas.tuerp.instance.user.option',
        string='Usuario',
        domain="[('xas_wizard_id', '=', id)]",
    )
    xas_confirm_superuser = fields.Boolean(string='Acceder temporalmente como superusuario')

    @api.model
    def create_for_instance(self, instance, support_request):
        """Crea el asistente y guarda opciones temporales para evitar la caché de campos Selection."""
        wizard = self.create({
            'xas_instance_id': instance.id,
            'xas_support_request_id': support_request.id,
        })
        try:
            with Registry(instance.xas_database_name).cursor() as cursor:
                target_env = api.Environment(cursor, SUPERUSER_ID, {})
                internal_group = target_env.ref('base.group_user')
                users = target_env['res.users'].sudo().search([
                    ('active', '=', True),
                    ('share', '=', False),
                    ('all_group_ids', 'in', internal_group.ids),
                ], order='name, login')
                for user in users:
                    self.env['xas.tuerp.instance.user.option'].create({
                        'name': '%s (%s)' % (user.name, user.login),
                        'xas_wizard_id': wizard.id,
                        'xas_target_user_id': user.id,
                        'xas_login': user.login,
                    })
        except Exception as error:
            wizard.unlink()
            raise ValidationError('No fue posible consultar los usuarios de la instancia: %s' % error) from error
        if not wizard.xas_user_option_ids:
            wizard.unlink()
            raise ValidationError('La instancia no tiene usuarios internos activos disponibles.')
        return wizard

    xas_user_option_ids = fields.One2many(
        'xas.tuerp.instance.user.option', 'xas_wizard_id', string='Usuarios disponibles', readonly=True,
    )

    def action_connect(self):
        """Conecta con la modalidad elegida explícitamente en el asistente."""
        self.ensure_one()
        return self._connect_to_instance(superuser=bool(self.xas_confirm_superuser))

    def action_connect_superuser(self):
        """Acceso técnico excepcional, limitado por la vigencia del soporte."""
        return self._connect_to_instance(superuser=True)

    def _connect_to_instance(self, superuser=False):
        self.ensure_one()
        instance = self.xas_instance_id
        support_request = self.xas_support_request_id
        support_request._check_assigned_technician()
        if superuser and not self.xas_confirm_superuser:
            raise ValidationError('Confirma que necesitas acceso temporal como superusuario.')
        if not superuser and not self.xas_user_option_id:
            raise ValidationError('Selecciona un usuario antes de conectar.')
        raw_token = secrets.token_urlsafe(48)
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        try:
            with Registry(instance.xas_database_name).cursor() as cursor:
                target_env = api.Environment(cursor, SUPERUSER_ID, {})
                if superuser:
                    user = target_env.ref('base.user_root')
                    target_login = 'Superusuario de Odoo'
                else:
                    option = self.xas_user_option_id
                    user = target_env['res.users'].sudo().search([
                        ('id', '=', option.xas_target_user_id),
                        ('login', '=', option.xas_login),
                        ('active', '=', True),
                        ('share', '=', False),
                    ], limit=1)
                    target_login = option.xas_login
                if not user or user.share or (
                    not superuser and (not user.active or not user.has_group('base.group_user'))
                ):
                    raise ValidationError('El usuario seleccionado no está disponible para acceso interno.')
                # Preparar el enlace no inicia el plazo: sólo su consumo en
                # la base cliente marca la primera conexión efectiva.
                support_request._ensure_access_available()
                target_env['xas.tuerp.access.token'].sudo().create({
                    'xas_token_hash': token_hash,
                    'xas_user_id': user.id,
                    'xas_expires_at': fields.Datetime.now() + timedelta(seconds=60),
                    'xas_requested_by': 'support:%s:%s' % (
                        support_request.id, self.env.user.login,
                    ),
                    'xas_native_support': superuser,
                })
                cursor.commit()
        except ValidationError:
            raise
        except Exception as error:
            raise ValidationError('No fue posible preparar el acceso a la instancia: %s' % error) from error

        support_request.write({'xas_target_login': target_login})
        # El técnico sólo tiene acceso funcional al ticket y a la instancia.
        # La publicación se eleva únicamente para crear el apunte de auditoría,
        # conservando al técnico real como autor del mensaje.
        audit_author_id = self.env.user.partner_id.id
        support_request.sudo().message_post(body=(
            'El técnico %(technician)s preparó un enlace temporal para entrar como %(login)s. '
            'El plazo de acceso comenzará al entrar a la base cliente.'
        ) % {
            'technician': self.env.user.name,
            'login': target_login,
        }, author_id=audit_author_id)
        instance.sudo().message_post(body=(
            'El técnico %(technician)s preparó el acceso para atender “%(subject)s” '
            'como el usuario %(login)s.'
        ) % {
            'technician': self.env.user.name,
            'subject': support_request.xas_subject,
            'login': target_login,
        }, author_id=audit_author_id)
        base_url = _instance_base_url(instance.xas_database_name)
        query = urlencode({'token': raw_token})
        return {
            'type': 'ir.actions.act_url',
            'url': '%s/xas/access?%s' % (base_url, query),
            'target': 'new',
        }


class InstanceUserOption(models.TransientModel):
    _name = 'xas.tuerp.instance.user.option'
    _description = 'Usuario disponible de instancia'
    _order = 'name'

    name = fields.Char(string='Usuario', required=True, readonly=True)
    xas_wizard_id = fields.Many2one(
        'xas.tuerp.instance.user.wizard', string='Asistente', required=True, ondelete='cascade', readonly=True,
    )
    xas_target_user_id = fields.Integer(string='Identificador del usuario', required=True, readonly=True)
    xas_login = fields.Char(string='Acceso', required=True, readonly=True)
