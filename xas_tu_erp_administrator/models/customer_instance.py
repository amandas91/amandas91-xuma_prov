# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

from datetime import timedelta
import hashlib
import logging
import re
import secrets
import time
from urllib.parse import urlencode

from passlib.context import CryptContext

from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.modules.registry import Registry

from .database_management import drop_managed_database, managed_database_exists


_logger = logging.getLogger(__name__)

# PBKDF2 evita almacenar contraseñas reversibles y aplica un costo elevado ante intentos de fuerza bruta.
PASSWORD_CONTEXT = CryptContext(
    schemes=['pbkdf2_sha512'],
    pbkdf2_sha512__rounds=600_000,
)
PROVISIONING_RETRY_PATTERN = re.compile(r'^PROVISIONING_RETRY_COUNT=(\d+)$', re.MULTILINE)
CUSTOMER_DOMAIN = 'analyticaspace.online'


def _instance_base_url(database_name):
    """Devuelve el origen publico exclusivo de una base cliente."""
    database_label = (database_name or '').strip().lower()
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', database_label):
        raise ValidationError(
            'El nombre de la base debe ser una etiqueta DNS valida para generar su subdominio.'
        )
    return 'https://%s.%s' % (database_label, CUSTOMER_DOMAIN)


def _backend_route_prefix(env):
    return (
        env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.backend_route_prefix',
            'tu_erp',
        )
        or 'tu_erp'
    ).strip().strip('/').lower()


def _instance_access_url(env, database_name):
    return '%s/%s' % (_instance_base_url(database_name), _backend_route_prefix(env))


class TuErpCustomerInstance(models.Model):
    """Concentra la identidad del cliente, su base provisionada y su suscripción."""

    _name = 'xas.tuerp.customer.instance'
    _description = 'Cuenta e instancia TU ERP'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _rec_name = 'xas_business_name'
    _order = 'create_date desc'

    xas_business_name = fields.Char(string='Nombre del negocio', required=True, index=True, tracking=True)
    xas_login = fields.Char(string='Usuario', required=True, index=True)
    xas_email = fields.Char(string='Correo', required=True, index=True)
    xas_password_hash = fields.Char(
        string='Hash de contraseña',
        required=True,
        copy=False,
        groups='base.group_system',
    )
    xas_database_name = fields.Char(string='Nombre de la base', required=True, index=True)
    xas_database_creation_status = fields.Selection(
        [
            ('created', 'Base creada'),
            ('not_created', 'Base no creada'),
        ],
        string='Estado de la base',
        compute='_compute_database_creation_status',
    )
    xas_access_url = fields.Char(string='URL de acceso')
    xas_platform_version = fields.Char(string='Versión de plataforma', default='19.0')
    active = fields.Boolean(string='Activo', default=True)
    state = fields.Selection(
        [
            ('provisioning', 'Pendiente de activación'),
            ('active', 'Activa'),
            ('suspended', 'Suspendida'),
            ('cancelled', 'Cancelada'),
            ('error', 'Error'),
        ],
        string='Estado de la instancia',
        required=True,
        default='provisioning',
        index=True,
        tracking=True,
    )
    xas_plan_id = fields.Many2one(
        'xas.tuerp.subscription.plan',
        string='Plan',
        ondelete='restrict',
    )
    xas_plan_color = fields.Char(
        string='Color del plan',
        related='xas_plan_id.xas_card_color',
        readonly=True,
    )
    xas_subscription_state = fields.Selection(
        [
            ('trial', 'Prueba'),
            ('active', 'Activa'),
            ('past_due', 'Pago pendiente'),
            ('suspended', 'Suspendida'),
            ('cancelled', 'Cancelada'),
        ],
        string='Estado de suscripción',
        required=True,
        default='trial',
        index=True,
    )
    xas_subscription_start = fields.Date(string='Inicio de suscripción', default=fields.Date.context_today, tracking=True)
    xas_subscription_end = fields.Date(string='Fin de suscripción', tracking=True)
    xas_contracted_billing_period = fields.Selection(
        [('monthly', 'Mensual'), ('yearly', 'Anual')],
        string='Periodo contratado', readonly=True, default='monthly',
    )
    xas_trial_end = fields.Date(string='Fin del periodo de prueba', tracking=True)
    xas_auto_renew = fields.Boolean(string='Renovación automática', default=True)
    xas_mp_preapproval_id = fields.Char(
        string='Suscripción Mercado Pago', readonly=True, copy=False, index=True,
    )
    xas_previous_plan_id = fields.Many2one(
        'xas.tuerp.subscription.plan', string='Último plan contratado', readonly=True,
        ondelete='restrict',
    )
    xas_renewal_required = fields.Boolean(
        string='Requiere renovación', readonly=True, default=False, index=True,
    )
    xas_last_login_at = fields.Datetime(string='Último acceso', readonly=True)
    xas_login_count = fields.Integer(string='Cantidad de accesos', readonly=True, default=0)
    xas_scheduled_deletion_at = fields.Datetime(
        string='Eliminación programada', readonly=True, copy=False, index=True,
    )
    xas_warning_3_days_sent_at = fields.Datetime(
        string='Primer aviso enviado', readonly=True, copy=False,
    )
    xas_warning_1_day_sent_at = fields.Datetime(
        string='Aviso final enviado', readonly=True, copy=False,
    )
    xas_deletion_status = fields.Selection(
        [
            ('protected', 'Protegida'),
            ('safe', 'Plazo normal'),
            ('warning', 'Primer aviso'),
            ('critical', 'Aviso final'),
            ('overdue', 'Vencida'),
            ('disabled', 'Desactivada'),
            ('pending', 'Pendiente'),
            ('not_applicable', 'No aplica'),
        ],
        string='Estado de eliminación',
        compute='_compute_deletion_indicator',
    )
    xas_deletion_status_label = fields.Char(
        string='Plazo de eliminación',
        compute='_compute_deletion_indicator',
    )
    xas_notes = fields.Text(string='Notas internas')
    xas_ads_removed = fields.Boolean(string='Sin anuncios', readonly=True, tracking=True)
    xas_ads_removed_at = fields.Datetime(string='Anuncios retirados desde', readonly=True)
    xas_support_request_ids = fields.One2many(
        'xas.tuerp.support.request', 'xas_instance_id', string='Soportes', readonly=True,
    )
    xas_recurring_charge_ids = fields.One2many(
        'xas.tuerp.mercado.pago.transaction',
        'xas_instance_id',
        string='Cargos recurrentes',
        domain=[('xas_payment_flow', '=', 'subscription')],
        readonly=True,
        groups='base.group_system',
    )
    xas_support_request_count = fields.Integer(
        string='Soportes', compute='_compute_support_request_count',
    )
    xas_active_support_request_count = fields.Integer(
        string='Tickets activos', compute='_compute_active_support_request_count',
    )

    @api.depends('xas_database_name')
    def _compute_database_creation_status(self):
        """Show the real PostgreSQL database state, independently of provisioning."""
        for instance in self:
            database_name = (instance.xas_database_name or '').strip()
            instance.xas_database_creation_status = (
                'created'
                if managed_database_exists(self.env.cr, database_name)
                else 'not_created'
            )

    def _compute_support_request_count(self):
        grouped = self.env['xas.tuerp.support.request']._read_group(
            [('xas_instance_id', 'in', self.ids)], ['xas_instance_id'], ['__count'],
        )
        counts = {instance.id: count for instance, count in grouped}
        for instance in self:
            instance.xas_support_request_count = counts.get(instance.id, 0)

    @api.depends(
        'xas_support_request_ids.xas_state',
        'xas_support_request_ids.xas_access_expires_at',
        'xas_support_request_ids.xas_requested_at',
        'xas_support_request_ids.xas_connected_at',
    )
    def _compute_active_support_request_count(self):
        """Cuenta sólo tickets abiertos cuyo acceso técnico sigue vigente."""
        now = fields.Datetime.now()
        counts = dict.fromkeys(self.ids, 0)
        requests = self.env['xas.tuerp.support.request'].search([
            ('xas_instance_id', 'in', self.ids),
            ('xas_state', 'in', ('open', 'waiting_access', 'authorized', 'in_progress')),
        ])
        for support_request in requests:
            if support_request.xas_state in ('open', 'waiting_access') or support_request._effective_access_expiry() > now:
                counts[support_request.xas_instance_id.id] += 1
        for instance in self:
            instance.xas_active_support_request_count = counts[instance.id]

    @api.depends(
        'active',
        'state',
        'xas_plan_id',
        'xas_plan_id.xas_level',
        'xas_subscription_state',
        'xas_scheduled_deletion_at',
    )
    def _compute_deletion_indicator(self):
        """Resume en el kanban la misma política utilizada por el cron."""
        enabled = self._automatic_deletion_enabled()
        warning_days = self._deletion_policy_integer('database_warning_days', 3)
        final_warning_days = self._deletion_policy_integer(
            'database_final_warning_days', 1,
        )
        basic_plan = self._basic_plan()
        now = fields.Datetime.now()
        today = fields.Date.context_today(self)
        for account in self:
            status = 'not_applicable'
            label = 'No aplica'
            operational = account.active and account.state in ('provisioning', 'active')
            if (
                operational
                and basic_plan
                and account.xas_plan_id
                and account.xas_plan_id != basic_plan
            ):
                status = 'protected'
                label = 'Protegida por suscripción'
            elif not enabled:
                status = 'disabled'
                label = 'Eliminación desactivada'
            elif (
                operational
                and basic_plan
                and account.xas_plan_id == basic_plan
                and account.xas_subscription_state == 'trial'
            ):
                deadline = account.xas_scheduled_deletion_at
                if not deadline:
                    status = 'pending'
                    label = 'Plazo por calcular'
                elif deadline <= now:
                    status = 'overdue'
                    label = 'Eliminación pendiente'
                else:
                    remaining_days = (
                        fields.Datetime.to_datetime(deadline).date() - today
                    ).days
                    period = (
                        'menos de 1 día'
                        if remaining_days <= 0
                        else '%s día%s' % (remaining_days, '' if remaining_days == 1 else 's')
                    )
                    if remaining_days <= final_warning_days:
                        status = 'critical'
                        label = 'Urgente: queda %s' % period
                    elif remaining_days <= warning_days:
                        status = 'warning'
                        label = 'Aviso: quedan %s' % period
                    else:
                        status = 'safe'
                        label = 'Quedan %s' % period
            account.xas_deletion_status = status
            account.xas_deletion_status_label = label

    # Estas restricciones impiden que dos clientes compartan identidad, correo o base por un error de integración.
    _login_unique = models.Constraint('unique(xas_login)', 'El usuario ya está registrado.')
    _email_unique = models.Constraint('unique(xas_email)', 'El correo ya está registrado.')
    _database_unique = models.Constraint('unique(xas_database_name)', 'El nombre de la base ya está registrado.')

    @api.model_create_multi
    def create(self, values_list):
        """Normaliza identificadores y calcula el periodo de prueba antes de crear las cuentas."""
        for values in values_list:
            values['xas_login'] = (values.get('xas_login') or '').strip().lower()
            values['xas_email'] = (values.get('xas_email') or '').strip().lower()
            values['xas_database_name'] = (values.get('xas_database_name') or '').strip().lower()
            if not values.get('xas_trial_end'):
                xas_trial_days = 15
                if values.get('xas_plan_id'):
                    plan = self.env['xas.tuerp.subscription.plan'].browse(values['xas_plan_id'])
                    xas_trial_days = plan.xas_trial_days
                values['xas_trial_end'] = fields.Date.context_today(self) + timedelta(days=xas_trial_days)
        accounts = super().create(values_list)
        accounts._refresh_scheduled_deletion()
        return accounts

    def write(self, values):
        """Mantiene normalizados los campos que se utilizan como llaves de búsqueda."""
        protected_identity_fields = {'xas_login', 'xas_email'} & set(values)
        if protected_identity_fields and not self.env.user.has_group('base.group_system'):
            raise AccessError(
                'Solo un administrador puede modificar el usuario o correo de una instancia.'
            )
        for field_name in ('xas_login', 'xas_email', 'xas_database_name'):
            if field_name in values:
                values[field_name] = (values[field_name] or '').strip().lower()
        result = super().write(values)
        if values.get('state') == 'active':
            self._sync_registered_user_name()
        return result

    def _sync_registered_user_name(self):
        """Usa el nombre registrado para el administrador inicial de cada base."""
        for instance in self:
            if not instance.xas_database_name or not instance.xas_login:
                continue
            try:
                with Registry(instance.xas_database_name).cursor() as cursor:
                    target_env = api.Environment(cursor, SUPERUSER_ID, {})
                    user = target_env['res.users'].search([
                        ('login', '=', instance.xas_email),
                        ('active', '=', True),
                    ], limit=1)
                    if user and user.name in ('Administrator', 'Administrador'):
                        user.name = instance.xas_login[:1].upper() + instance.xas_login[1:]
                        cursor.commit()
            except Exception:
                _logger.exception('No se pudo sincronizar el nombre del usuario en %s.', instance.xas_database_name)

    @api.model
    def _deletion_policy_integer(self, parameter, default):
        value = self.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.%s' % parameter,
            str(default),
        )
        try:
            return max(int(value), 1)
        except (TypeError, ValueError):
            return default

    @api.model
    def _automatic_deletion_enabled(self):
        value = self.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.auto_delete_inactive_databases',
            'False',
        )
        return str(value).strip().lower() in ('1', 'true', 'yes', 'on')

    def _activity_reference(self):
        self.ensure_one()
        return self.xas_last_login_at or self.create_date or fields.Datetime.now()

    def _refresh_scheduled_deletion(self, activity_at=None):
        """Recalcula la caducidad y descarta avisos anteriores tras nueva actividad."""
        inactivity_days = self._deletion_policy_integer('database_inactivity_days', 15)
        for account in self.sudo():
            reference = activity_at or account._activity_reference()
            account.with_context(xas_deletion_schedule_write=True).write({
                'xas_scheduled_deletion_at': reference + timedelta(days=inactivity_days),
                'xas_warning_3_days_sent_at': False,
                'xas_warning_1_day_sent_at': False,
            })
        return True

    @api.model
    def report_account_activity(self, database_name):
        """Recibe el latido de una base cliente y reinicia su plazo de inactividad."""
        self._check_service_access()
        account = self.sudo().search([
            ('xas_database_name', '=', (database_name or '').strip().lower()),
        ], limit=1)
        if not account:
            raise ValidationError('La base no está registrada en Administración TU ERP.')
        now = fields.Datetime.now()
        account.write({
            'xas_last_login_at': now,
        })
        account._refresh_scheduled_deletion(activity_at=now)
        return True

    @api.model
    def _check_service_access(self):
        """Limita los métodos RPC al usuario técnico o a administradores del sistema."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Solo un administrador puede utilizar los servicios de cuentas TU ERP.')

    @api.model
    def _safe_values(self, account):
        """Devuelve al login solamente datos operativos; nunca expone el hash de contraseña."""
        account._expire_subscription_if_needed()
        return {
            'id': account.id,
            'xas_business_name': account.xas_business_name,
            'xas_login': account.xas_login,
            'xas_email': account.xas_email,
            'xas_database_name': account.xas_database_name,
            'xas_access_url': account.xas_access_url,
            'state': account.state,
            'xas_subscription_state': account.xas_subscription_state,
            'xas_subscription_end': account.xas_subscription_end.isoformat() if account.xas_subscription_end else False,
            'xas_trial_end': account.xas_trial_end.isoformat() if account.xas_trial_end else False,
            'plan_code': account.xas_plan_id.xas_code or False,
            'plan_name': account.xas_plan_id.name or 'Sin plan',
            'plan_color': account.xas_plan_id.xas_card_color or '#6C757D',
            'billing_period': account.xas_contracted_billing_period or 'monthly',
            'billing_years': 1,
            'subscription_end': account.xas_subscription_end.isoformat() if account.xas_subscription_end else False,
            'renewal_required': account.xas_renewal_required,
            'auto_renew': bool(account.xas_auto_renew and account.xas_mp_preapproval_id),
            'renewal_plan_code': account.xas_previous_plan_id.xas_code or False,
            'renewal_plan_name': account.xas_previous_plan_id.name or False,
            'xas_ads_removed': account.xas_ads_removed,
            'xas_ads_removed_at': account.xas_ads_removed_at.isoformat() if account.xas_ads_removed_at else False,
        }

    def _basic_plan(self):
        """Obtiene el plan activo con el nivel más bajo configurado."""
        return self.env['xas.tuerp.subscription.plan'].sudo().search(
            [('active', '=', True)], order='xas_level, xas_sequence, id', limit=1,
        )

    def _expire_subscription_if_needed(self):
        """Baja una suscripción vencida al nivel básico y conserva el plan a renovar."""
        today = fields.Date.context_today(self)
        basic_plan = self._basic_plan()
        for account in self.sudo():
            if (
                account.xas_subscription_end
                and account.xas_subscription_end < today
                and account.xas_plan_id
                and account.xas_plan_id != basic_plan
            ):
                previous_plan = account.xas_plan_id
                account.write({
                    'xas_previous_plan_id': previous_plan.id,
                    'xas_plan_id': basic_plan.id if basic_plan else False,
                    'xas_subscription_state': 'trial' if basic_plan else 'past_due',
                    'xas_subscription_start': False,
                    'xas_subscription_end': False,
                    'xas_auto_renew': False,
                    'xas_renewal_required': True,
                    'xas_ads_removed': False,
                    'xas_ads_removed_at': False,
                })
                # El plazo inicia al regresar al plan inicial, no desde una
                # actividad ocurrida mientras el plan pagado seguía vigente.
                account._refresh_scheduled_deletion(activity_at=fields.Datetime.now())
                try:
                    with Registry(account.xas_database_name).cursor() as cursor:
                        target_env = api.Environment(cursor, SUPERUSER_ID, {})
                        params = target_env['ir.config_parameter'].sudo()
                        params.set_param('xas_tu_erp_base.ads_removed', False)
                        params.set_param('xas_tu_erp_base.ads_removed_at', '')
                        params.set_param('xas_tu_erp_base.plan_code', basic_plan.xas_code if basic_plan else '')
                        params.set_param('xas_tu_erp_base.plan_name', basic_plan.name if basic_plan else 'Sin plan')
                        params.set_param('xas_tu_erp_base.subscription_end', '')
                        params.set_param('xas_tu_erp_base.renewal_required', True)
                        cursor.commit()
                except Exception:
                    _logger.exception(
                        'La suscripción de %s venció, pero no se sincronizó la base cliente.',
                        account.xas_database_name,
                    )
        return True

    @api.model
    def cron_expire_subscriptions(self):
        """Revisa diariamente las vigencias mensuales terminadas."""
        expired = self.sudo().search([
            ('xas_subscription_end', '<', fields.Date.context_today(self)),
            ('xas_subscription_end', '!=', False),
        ])
        return expired._expire_subscription_if_needed()

    @api.model
    def register_account(self, values):
        """Registra desde Flask una cuenta nueva y genera internamente su hash seguro."""
        self._check_service_access()
        required_fields = ('xas_business_name', 'xas_login', 'xas_email', 'password', 'xas_database_name')
        missing_fields = [field_name for field_name in required_fields if not values.get(field_name)]
        if missing_fields:
            raise ValidationError('Faltan campos obligatorios: %s' % ', '.join(missing_fields))

        xas_login = values['xas_login'].strip().lower()
        xas_email = values['xas_email'].strip().lower()
        xas_database_name = values['xas_database_name'].strip().lower()
        duplicate_domain = Domain.OR([
            [('xas_login', '=', xas_login)],
            [('xas_email', '=', xas_email)],
            [('xas_database_name', '=', xas_database_name)],
        ])
        if self.sudo().search_count(duplicate_domain):
            raise ValidationError('El usuario, correo o nombre de base ya está registrado.')

        # La lista explícita evita que el cliente RPC escriba campos administrativos no autorizados.
        account_values = {
            'xas_business_name': values['xas_business_name'].strip(),
            'xas_login': xas_login,
            'xas_email': xas_email,
            'xas_password_hash': PASSWORD_CONTEXT.hash(values['password']),
            'xas_database_name': xas_database_name,
            'xas_access_url': _instance_access_url(self.env, xas_database_name),
            'xas_platform_version': values.get('xas_platform_version') or '19.0',
            'state': values.get('state') if values.get('state') in dict(self._fields['state'].selection) else 'provisioning',
            'xas_subscription_state': 'trial',
        }
        # El plan de prueba instalado con el módulo se asigna por defecto y puede cambiarse posteriormente desde el tablero.
        trial_plan = self.env.ref(
            'xas_tu_erp_administrator.subscription_plan_trial',
            raise_if_not_found=False,
        )
        if trial_plan:
            account_values['xas_plan_id'] = trial_plan.id
        account = self.sudo().create(account_values)
        _logger.info('Cuenta central TU ERP creada: %s (%s)', account.xas_login, account.xas_database_name)
        return self._safe_values(account)

    @api.model
    def get_registration_video_url(self):
        """Entrega al portal el video configurado para la espera de aprovisionamiento."""
        self._check_service_access()
        return self.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.registration_video_url',
            'https://www.youtube.com/watch?v=7XPGU7dmZXg&list=RD7XPGU7dmZXg&start_radio=1&t=418s',
        )

    @api.model
    def authenticate_account(self, identifier, password):
        """Valida credenciales y estados de servicio para autorizar el acceso desde Flask."""
        self._check_service_access()
        normalized_identifier = (identifier or '').strip().lower()
        account = self.sudo().search(
            Domain.OR([[('xas_login', '=', normalized_identifier)], [('xas_email', '=', normalized_identifier)]]),
            limit=1,
        )
        if not account or not password or not PASSWORD_CONTEXT.verify(password, account.xas_password_hash):
            return {'authenticated': False, 'reason': 'invalid_credentials'}
        if not account.active or account.state != 'active':
            return {'authenticated': False, 'reason': 'instance_%s' % account.state}
        if account.xas_subscription_state not in ('trial', 'active'):
            return {'authenticated': False, 'reason': 'subscription_%s' % account.xas_subscription_state}

        now = fields.Datetime.now()
        account.sudo().write({
            'xas_last_login_at': now,
            'xas_login_count': account.xas_login_count + 1,
        })
        account._refresh_scheduled_deletion(activity_at=now)
        result = self._safe_values(account)
        result['authenticated'] = True
        return result

    @api.model
    def get_account(self, identifier):
        """Consulta una cuenta por usuario, correo o base para validaciones de duplicidad y sincronización."""
        self._check_service_access()
        normalized_identifier = (identifier or '').strip().lower()
        account = self.sudo().search(
            Domain.OR([
                [('xas_login', '=', normalized_identifier)],
                [('xas_email', '=', normalized_identifier)],
                [('xas_database_name', '=', normalized_identifier)],
            ]),
            limit=1,
        )
        return self._safe_values(account) if account else False

    @api.model
    def record_provisioning_error(self, identifier, stage, detail):
        """Conserva en la instancia el motivo de un fallo sin almacenar secretos."""
        self._check_service_access()
        normalized_identifier = (identifier or '').strip().lower()
        account = self.sudo().search(
            Domain.OR([
                [('xas_login', '=', normalized_identifier)],
                [('xas_email', '=', normalized_identifier)],
                [('xas_database_name', '=', normalized_identifier)],
            ]),
            limit=1,
        )
        if not account:
            return False

        safe_stage = re.sub(r'[\r\n\t]+', ' ', str(stage or 'Etapa no identificada')).strip()[:160]
        safe_detail = re.sub(r'[\r\n\t]+', ' ', str(detail or 'Sin detalle técnico')).strip()
        safe_detail = re.sub(
            r'''(?ix)
                (["']?(?:password|passwd|token|secret|authorization|cookie)["']?\s*[=:]\s*)
                (?:bearer\s+)?[^,;}\]]+
            ''',
            r'\1[PROTEGIDO]',
            safe_detail,
        )[:4000]
        timestamp = fields.Datetime.to_string(fields.Datetime.now())
        entry = '[%s] Error de aprovisionamiento — %s: %s' % (
            timestamp,
            safe_stage,
            safe_detail,
        )
        previous_notes = (account.xas_notes or '').strip()
        combined_notes = '%s\n%s' % (previous_notes, entry) if previous_notes else entry
        account.write({
            'state': 'error',
            # Se limita el historial para evitar que reintentos indefinidos
            # hagan crecer sin control el registro administrativo.
            'xas_notes': combined_notes[-12000:],
        })
        _logger.error(
            'Aprovisionamiento fallido registrado para %s en la etapa %s.',
            account.xas_database_name,
            safe_stage,
        )
        return True

    @api.model
    def repair_account_provisioning(self, identifier):
        """Reanuda de forma segura los módulos pendientes de una instancia ya creada."""
        self._check_service_access()
        normalized_identifier = (identifier or '').strip().lower()
        account = self.sudo().search(
            Domain.OR([
                [('xas_login', '=', normalized_identifier)],
                [('xas_email', '=', normalized_identifier)],
                [('xas_database_name', '=', normalized_identifier)],
            ]),
            limit=1,
        )
        if not account:
            return {'success': False, 'message': 'La cuenta indicada no existe.'}
        if account.state == 'active':
            return {'success': True, 'account': self._safe_values(account)}
        if account.state not in ('error', 'provisioning'):
            return {
                'success': False,
                'message': 'La instancia no se encuentra en un estado que permita repararla.',
            }

        required_modules = (
            'l10n_mx_cfdi_account',
            'xas_tu_erp_base',
            'xas_sw_cfdi',
            'xas_sw_cfdi_client',
            'xas_home_dashboard',
        )
        retry_match = PROVISIONING_RETRY_PATTERN.search(account.xas_notes or '')
        retry_count = int(retry_match.group(1)) if retry_match else 0
        try:
            # Cada intento usa un cursor nuevo. Los trabajos programados de la
            # base recién creada pueden bloquear brevemente ir_cron durante la
            # instalación, por lo que esos conflictos se reintentan sin que el
            # usuario tenga que volver a abrir el enlace.
            for module_name in required_modules:
                for install_attempt in range(1, 6):
                    try:
                        with Registry(account.xas_database_name).cursor() as cursor:
                            target_env = api.Environment(cursor, SUPERUSER_ID, {})
                            target_env['ir.module.module'].sudo().update_list()
                            module = target_env['ir.module.module'].sudo().search([
                                ('name', '=', module_name),
                            ], limit=1)
                            if not module:
                                raise ValidationError('No se encontró el módulo requerido %s.' % module_name)
                            if module.state != 'installed':
                                module.button_immediate_install()
                            cursor.commit()
                        break
                    except Exception as install_error:
                        error_text = str(install_error).lower()
                        transient_error = any(marker in error_text for marker in (
                            'could not obtain lock on row',
                            'locknotavailable',
                            'could not serialize access',
                            'deadlock detected',
                        ))
                        if not transient_error or install_attempt == 5:
                            raise
                        _logger.warning(
                            'Conflicto transitorio al instalar %s en %s; reintento %s de 5.',
                            module_name,
                            account.xas_database_name,
                            install_attempt + 1,
                        )
                        time.sleep(install_attempt * 3)

            with Registry(account.xas_database_name).cursor() as cursor:
                target_env = api.Environment(cursor, SUPERUSER_ID, {})
                pending_modules = target_env['ir.module.module'].sudo().search([
                    ('name', 'in', required_modules),
                    ('state', '!=', 'installed'),
                ]).mapped('name')
                if pending_modules:
                    raise ValidationError(
                        'Continúan pendientes los módulos: %s.' % ', '.join(pending_modules)
                    )
                # Las bases nuevas se ofrecen con MXN. Si el primer intento
                # falló antes de este paso, el reintento debe completar la
                # misma configuración que realiza el flujo inicial.
                mxn = target_env['res.currency'].sudo().with_context(
                    active_test=False,
                ).search([('name', '=', 'MXN')], limit=1)
                if not mxn:
                    raise ValidationError('No se encontró la moneda MXN en la base pendiente.')
                company = target_env.company
                company.sudo().write({'currency_id': mxn.id})
                if not target_env['sale.order'].sudo().search_count([]):
                    pricelist = target_env['product.pricelist'].sudo().search([], order='id', limit=1)
                    if pricelist:
                        pricelist.write({'currency_id': mxn.id})
                cursor.commit()

            account._sync_backend_route_prefix()

            account.write({
                'state': 'active',
                'xas_notes': False,
            })
            return {'success': True, 'account': self._safe_values(account)}
        except Exception as error:
            retry_count += 1
            _logger.exception(
                'No fue posible reparar el aprovisionamiento de %s (intento %s de 5).',
                account.xas_database_name,
                retry_count,
            )
            if retry_count >= 5:
                database_name = account.xas_database_name
                if database_name == self.env.cr.dbname:
                    raise ValidationError('No se puede eliminar la base administrativa actual.')
                try:
                    deleted = drop_managed_database(database_name)
                    if not deleted:
                        _logger.warning(
                            'La base incompleta %s ya no existía al agotar los reintentos.',
                            database_name,
                        )
                    account.unlink()
                    return {
                        'success': False,
                        'exhausted': True,
                        'retry_count': retry_count,
                        'message': 'Se agotaron los intentos de preparación de la instancia.',
                    }
                except Exception as cleanup_error:
                    _logger.exception(
                        'No fue posible limpiar completamente la instancia %s.',
                        database_name,
                    )
                    account.write({
                        'state': 'error',
                        'xas_notes': (
                            'PROVISIONING_RETRY_COUNT=%s\n'
                            'Falló la limpieza automática: %s'
                        ) % (retry_count, cleanup_error),
                    })
                    return {
                        'success': False,
                        'exhausted': False,
                        'retry_count': retry_count,
                        'message': 'No fue posible limpiar completamente la instancia.',
                    }
            account.write({
                'state': 'error',
                'xas_notes': (
                    'PROVISIONING_RETRY_COUNT=%s\n'
                    'Último intento automático de aprovisionamiento: %s'
                ) % (retry_count, error),
            })
            return {
                'success': False,
                'exhausted': False,
                'retry_count': retry_count,
                'message': 'La instancia aún no pudo terminar de prepararse.',
            }

    def action_resume_provisioning(self):
        """Reanuda desde el formulario una instancia detenida por un error."""
        self.ensure_one()
        if self.state != 'error':
            raise UserError('Sólo se pueden reintentar instancias que estén en error.')
        result = self.repair_account_provisioning(self.xas_database_name)
        if not result.get('success'):
            if result.get('exhausted'):
                raise UserError(
                    'Se agotaron los intentos de preparación y el registro fue liberado para un alta nueva.'
                )
            raise UserError(result.get('message') or 'No fue posible reanudar el aprovisionamiento.')
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Instancia preparada',
                'message': 'El aprovisionamiento pendiente terminó correctamente.',
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            },
        }

    @api.model
    def create_checkout_preference(self, database_name, values):
        """Crea un pago central para una instancia cliente identificada por su base."""
        self._check_service_access()
        account = self.sudo().search([
            ('xas_database_name', '=', (database_name or '').strip().lower()),
        ], limit=1)
        if not account:
            raise ValidationError('La instancia no está registrada en la administración central.')
        return self.env['xas.tuerp.mercado.pago.transaction'].sudo().create_checkout(
            account, values,
        )

    @api.model
    def cancel_automatic_renewal(self, database_name):
        """Cancela el cargo futuro en Mercado Pago y conserva el periodo ya pagado."""
        self._check_service_access()
        account = self.sudo().search([
            ('xas_database_name', '=', (database_name or '').strip().lower()),
        ], limit=1)
        if not account:
            raise ValidationError('La instancia no está registrada en la administración central.')
        if not account.xas_auto_renew or not account.xas_mp_preapproval_id:
            raise ValidationError('No hay una renovación automática activa que desactivar.')
        transaction = self.env['xas.tuerp.mercado.pago.transaction'].sudo().search([
            ('xas_instance_id', '=', account.id),
            ('xas_preapproval_id', '=', account.xas_mp_preapproval_id),
        ], limit=1)
        if not transaction:
            raise ValidationError('No se encontró la suscripción activa de Mercado Pago.')
        response = transaction._api_request(
            'PUT', '/preapproval/%s' % transaction.xas_preapproval_id,
            payload={'status': 'canceled'},
        )
        if response.get('status') not in ('cancelled', 'canceled'):
            raise ValidationError('Mercado Pago no confirmó la cancelación de la renovación.')
        transaction.write({
            'xas_preapproval_status': response['status'],
            'xas_status_detail': 'Renovación automática desactivada por el cliente.',
        })
        account.write({'xas_auto_renew': False, 'xas_mp_preapproval_id': False})
        return {
            'subscription_end': account.xas_subscription_end.isoformat()
            if account.xas_subscription_end else False,
        }

    @api.model
    def list_available_plans(self, database_name):
        """Devuelve todos los planes activos superiores al nivel vigente."""
        self._check_service_access()
        account = self.sudo().search([
            ('xas_database_name', '=', (database_name or '').strip().lower()),
        ], limit=1)
        if not account:
            raise ValidationError('La instancia no esta registrada en la administracion central.')
        current_level = account.xas_plan_id.xas_level if account.xas_plan_id else -1
        plans = self.env['xas.tuerp.subscription.plan'].sudo().search([
            ('active', '=', True),
            '|', ('xas_monthly_price', '>', 0), ('xas_yearly_price', '>', 0),
            ('xas_level', '>', current_level),
        ], order='xas_level, xas_sequence, name')
        return [{
            'code': plan.xas_code,
            'level': plan.xas_level,
            'name': plan.name,
            'description': plan.xas_description or '',
            'color': plan.xas_card_color,
            'features': plan.xas_features or '',
            'monthly_price': plan._price_for_period('monthly'),
            'yearly_price': plan._price_for_period('yearly'),
            'currency': plan.xas_currency_id.name,
            'currency_symbol': plan.xas_currency_id.symbol,
        } for plan in plans]

    @api.model
    def create_account_access_url(self, identifier):
        """Genera un acceso web de un solo uso para una sesión validada por Login App."""
        self._check_service_access()
        normalized_identifier = (identifier or '').strip().lower()
        account = self.sudo().search(
            Domain.OR([
                [('xas_login', '=', normalized_identifier)],
                [('xas_email', '=', normalized_identifier)],
            ]),
            limit=1,
        )
        if not account or not account.active or account.state != 'active':
            raise ValidationError('La instancia no está disponible para acceso.')
        if account.xas_subscription_state not in ('trial', 'active'):
            raise ValidationError('La suscripción no permite acceder a la instancia.')

        raw_token = secrets.token_urlsafe(48)
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        try:
            with Registry(account.xas_database_name).cursor() as cursor:
                target_env = api.Environment(cursor, SUPERUSER_ID, {})
                internal_group = target_env.ref('base.group_user')
                target_user = target_env['res.users'].sudo().search([
                    '|',
                    ('login', '=ilike', account.xas_email),
                    ('login', '=ilike', account.xas_login),
                    ('active', '=', True),
                    ('share', '=', False),
                    ('all_group_ids', 'in', internal_group.ids),
                ], limit=1)
                if not target_user:
                    raise ValidationError('No se encontró el usuario interno de esta cuenta.')
                target_env['xas.tuerp.access.token'].sudo().create({
                    'xas_token_hash': token_hash,
                    'xas_user_id': target_user.id,
                    'xas_expires_at': fields.Datetime.now() + timedelta(seconds=60),
                    'xas_requested_by': 'loginapp:%s' % normalized_identifier,
                })
                cursor.commit()
        except ValidationError:
            raise
        except Exception as error:
            raise ValidationError(
                'No fue posible preparar el acceso a la instancia: %s' % error
            ) from error

        base_url = _instance_base_url(account.xas_database_name)
        return '%s/xas/access?%s' % (base_url, urlencode({'token': raw_token}))

    @api.model
    def reset_account_password(self, identifier, password):
        """Sincroniza una recuperación validada por Login App con la instancia cliente.

        Este servicio nunca devuelve ni registra la contraseña. El cambio en
        ``res.users`` permite que la nueva clave funcione tanto desde Login App
        como al entrar directamente a la base Odoo del cliente.
        """
        self._check_service_access()
        normalized_identifier = (identifier or '').strip().lower()
        if not isinstance(password, str) or len(password) < 6:
            raise ValidationError('La nueva contraseña debe tener al menos 6 caracteres.')
        account = self.sudo().search(
            Domain.OR([
                [('xas_login', '=', normalized_identifier)],
                [('xas_email', '=', normalized_identifier)],
            ]),
            limit=1,
        )
        if not account or not account.active or account.state != 'active':
            raise ValidationError('La instancia no está disponible para cambiar la contraseña.')

        try:
            with Registry(account.xas_database_name).cursor() as cursor:
                target_env = api.Environment(cursor, SUPERUSER_ID, {})
                internal_group = target_env.ref('base.group_user')
                target_user = target_env['res.users'].sudo().search([
                    '|',
                    ('login', '=ilike', account.xas_email),
                    ('login', '=ilike', account.xas_login),
                    ('active', '=', True),
                    ('share', '=', False),
                    ('all_group_ids', 'in', internal_group.ids),
                ], limit=1)
                if not target_user:
                    raise ValidationError('No se encontró el usuario interno de esta cuenta.')
                target_user.write({'password': password})
                cursor.commit()
        except ValidationError:
            raise
        except Exception as error:
            _logger.exception('No fue posible actualizar la clave de la instancia %s.', account.xas_database_name)
            raise ValidationError('No fue posible actualizar la contraseña de la instancia.') from error

        # Se actualiza el hash central sólo después de confirmar la escritura
        # en Odoo; no se conserva ni se expone la contraseña en texto plano.
        account.write({'xas_password_hash': PASSWORD_CONTEXT.hash(password)})
        return {'success': True}

    @api.model
    def update_account(self, identifier, values):
        """Actualiza desde la integración solamente campos operativos previamente autorizados."""
        self._check_service_access()
        normalized_identifier = (identifier or '').strip().lower()
        account = self.sudo().search(
            Domain.OR([
                [('xas_login', '=', normalized_identifier)],
                [('xas_email', '=', normalized_identifier)],
                [('xas_database_name', '=', normalized_identifier)],
            ]),
            limit=1,
        )
        if not account:
            raise ValidationError('La cuenta indicada no existe.')

        allowed_fields = {
            'xas_business_name', 'xas_login', 'xas_email', 'xas_access_url', 'state', 'xas_subscription_state',
            'xas_subscription_start', 'xas_subscription_end', 'xas_trial_end', 'xas_auto_renew', 'xas_notes',
        }
        safe_values = {key: value for key, value in values.items() if key in allowed_fields}
        if values.get('password'):
            safe_values['xas_password_hash'] = PASSWORD_CONTEXT.hash(values['password'])
        account.write(safe_values)
        if account.state == 'active':
            account._sync_backend_route_prefix()
        return self._safe_values(account)

    def _sync_backend_route_prefix(self, route_prefix=None):
        """Propaga la ruta administrativa y conserva una URL de acceso coherente."""
        for account in self:
            prefix = (route_prefix or _backend_route_prefix(self.env)).strip().strip('/').lower()
            with Registry(account.xas_database_name).cursor() as cursor:
                target_env = api.Environment(cursor, SUPERUSER_ID, {})
                target_env['ir.config_parameter'].sudo().set_param(
                    'xas_tu_erp_base.backend_route_prefix',
                    prefix,
                )
                cursor.commit()
            account.sudo().write({
                'xas_access_url': '%s/%s' % (
                    _instance_base_url(account.xas_database_name),
                    prefix,
                ),
            })
        return True

    def _queue_database_notification(self, template_xmlid, record=None, **context):
        record = record or self
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if not template:
            _logger.error('No se encontró la plantilla de correo %s.', template_xmlid)
            return False
        email_to = getattr(record, 'xas_email', False)
        if not email_to:
            _logger.warning('No se envió %s porque el registro no tiene correo.', template_xmlid)
            return False
        # Estas notificaciones forman parte del historial operativo de la
        # instancia. Odoo elimina también el ``mail.message`` del chatter si
        # ``auto_delete`` está activo en el correo saliente.
        email_values = {
            'email_to': email_to,
            'auto_delete': False,
        }
        mail_server_id = self.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_administrator.database_mail_server_id',
        )
        if mail_server_id and str(mail_server_id).isdigit():
            server = self.env['ir.mail_server'].sudo().browse(int(mail_server_id)).exists()
            if server:
                email_values['mail_server_id'] = server.id
        mail_id = template.sudo().with_context(**context).send_mail(
            record.id,
            force_send=False,
            email_values=email_values,
        )
        return bool(mail_id)

    def _delete_inactive_database_from_admin(self):
        """Elimina una base vencida desde Admin y libera la cuenta solo al confirmarse."""
        self.ensure_one()
        if self.xas_database_name == self.env.cr.dbname:
            _logger.error('Se rechazó la eliminación automática de la base administrativa.')
            return False
        history_id = self.prepare_automatic_deletion(
            self.xas_database_name,
            'Base inactiva durante el plazo configurado.',
        )
        history = self.env['xas.tuerp.database.deletion.history'].sudo().browse(history_id)
        already_absent = not managed_database_exists(self.env.cr, self.xas_database_name)
        try:
            # Una baja previa puede haber eliminado PostgreSQL sin finalizar la cuenta.
            # La ausencia comprobada es un estado final válido, no un fallo de borrado.
            deleted = already_absent or bool(drop_managed_database(self.xas_database_name))
            if not deleted:
                deleted = not managed_database_exists(self.env.cr, self.xas_database_name)
        except Exception as error:
            _logger.exception('Falló la eliminación automática de %s.', self.xas_database_name)
            history.with_context(xas_allow_history_finalize=True).write({
                'xas_deletion_result': 'failed',
                'xas_deletion_details': str(error),
            })
            return False
        if not deleted:
            history.with_context(xas_allow_history_finalize=True).write({
                'xas_deletion_result': 'failed',
                'xas_deletion_details': 'El servicio de bases no confirmó la eliminación.',
            })
            return False

        history.with_context(xas_allow_history_finalize=True).write({
            'xas_deletion_result': 'deleted',
            'xas_deletion_details': (
                'Conciliación: se comprobó que la base ya no existe en PostgreSQL. '
                'No se ejecutó una nueva eliminación.'
                if already_absent else 'Eliminación de la base confirmada.'
            ),
        })
        try:
            if self._queue_database_notification(
                'xas_tu_erp_administrator.mail_template_database_deleted',
                record=history,
            ):
                history.with_context(xas_allow_history_finalize=True).write({
                    'xas_deletion_notice_sent_at': fields.Datetime.now(),
                })
        except Exception:
            _logger.exception(
                'La base %s fue eliminada, pero no se pudo encolar el aviso final.',
                self.xas_database_name,
            )
        self.unlink()
        return True

    @api.model
    def cron_manage_inactive_databases(self):
        """Avisa y elimina centralmente las bases que alcanzaron su fecha de caducidad."""
        if not self._automatic_deletion_enabled():
            return True
        warning_days = self._deletion_policy_integer('database_warning_days', 3)
        final_warning_days = self._deletion_policy_integer(
            'database_final_warning_days', 1,
        )
        now = fields.Datetime.now()
        today = fields.Date.context_today(self)
        basic_plan = self._basic_plan()
        if not basic_plan:
            _logger.warning(
                'No se procesó la eliminación automática porque no existe un plan inicial activo.',
            )
            return True
        accounts = self.sudo().search([
            ('active', '=', True),
            ('state', 'in', ('provisioning', 'active')),
            ('xas_plan_id', '=', basic_plan.id),
            ('xas_subscription_state', '=', 'trial'),
        ], order='xas_scheduled_deletion_at, id')
        for account in accounts:
            try:
                if not account.xas_scheduled_deletion_at:
                    account._refresh_scheduled_deletion()
                deadline = account.xas_scheduled_deletion_at
                if not deadline:
                    continue
                if deadline <= now:
                    account._delete_inactive_database_from_admin()
                    continue
                remaining_days = (fields.Datetime.to_datetime(deadline).date() - today).days
                if remaining_days <= final_warning_days:
                    if not account.xas_warning_1_day_sent_at and account._queue_database_notification(
                        'xas_tu_erp_administrator.mail_template_database_final_warning',
                        days_remaining=remaining_days,
                        scheduled_deletion_at=deadline,
                    ):
                        account.write({'xas_warning_1_day_sent_at': now})
                elif remaining_days <= warning_days:
                    if not account.xas_warning_3_days_sent_at and account._queue_database_notification(
                        'xas_tu_erp_administrator.mail_template_database_warning',
                        days_remaining=remaining_days,
                        scheduled_deletion_at=deadline,
                    ):
                        account.write({'xas_warning_3_days_sent_at': now})
            except Exception:
                _logger.exception(
                    'No se pudo procesar la caducidad automática de %s.',
                    account.xas_database_name,
                )
        return True

    @api.model
    def prepare_automatic_deletion(self, identifier, reason=None):
        """Registra una baja automática antes de permitir el borrado de la base cliente."""
        self._check_service_access()
        account = self.sudo().search([
            ('xas_database_name', '=', (identifier or '').strip().lower()),
        ], limit=1)
        if not account:
            raise ValidationError('La cuenta indicada no existe en el administrador central.')
        existing = self.env['xas.tuerp.database.deletion.history'].sudo().search([
            ('xas_original_instance_id', '=', account.id),
            ('xas_deletion_type', '=', 'automatic_expiration'),
            ('xas_deletion_result', '=', 'pending'),
        ], limit=1)
        if existing:
            existing.with_context(xas_allow_history_finalize=True).write({
                'xas_support_request_ids': [(6, 0, account.xas_support_request_ids.ids)],
            })
            return existing.id
        automatic_reason = self.env.ref(
            'xas_tu_erp_administrator.deletion_reason_automatic_expiration',
            raise_if_not_found=False,
        )
        history = self.env['xas.tuerp.database.deletion.history'].sudo().create({
            'xas_original_instance_id': account.id,
            'xas_business_name': account.xas_business_name,
            'xas_login': account.xas_login,
            'xas_email': account.xas_email,
            'xas_database_name': account.xas_database_name,
            'xas_access_url': account.xas_access_url,
            'xas_platform_version': account.xas_platform_version,
            'xas_previous_state': account.state,
            'xas_previous_subscription_state': account.xas_subscription_state,
            'xas_plan_name': account.xas_plan_id.name,
            'xas_plan_code': account.xas_plan_id.xas_code,
            'xas_subscription_start': account.xas_subscription_start,
            'xas_subscription_end': account.xas_subscription_end,
            'xas_trial_end': account.xas_trial_end,
            'xas_last_login_at': account.xas_last_login_at,
            'xas_login_count': account.xas_login_count,
            'xas_account_created_at': account.create_date,
            'xas_original_notes': account.xas_notes,
            'xas_deleted_at': fields.Datetime.now(),
            'xas_deleted_by_id': self.env.user.id,
            'xas_deletion_type': 'automatic_expiration',
            'xas_deletion_reason_id': automatic_reason.id if automatic_reason else False,
            'xas_deletion_reason': reason or 'Caducidad automática de la base cliente.',
            'xas_deletion_result': 'pending',
            'xas_support_request_ids': [(6, 0, account.xas_support_request_ids.ids)],
        })
        return history.id

    @api.model
    def finalize_automatic_deletion(self, history_id, deleted):
        """Confirma el resultado reportado por la base cliente y libera la cuenta si procede."""
        self._check_service_access()
        history = self.env['xas.tuerp.database.deletion.history'].sudo().browse(history_id).exists()
        if not history or history.xas_deletion_type != 'automatic_expiration':
            raise ValidationError('El historial automático indicado no existe.')
        history.with_context(xas_allow_history_finalize=True).write({
            'xas_deletion_result': 'deleted' if deleted else 'failed',
        })
        if deleted:
            account = self.sudo().search([
                ('xas_database_name', '=', history.xas_database_name),
            ], limit=1)
            if account:
                account.unlink()
        return True

    def _check_database_backup_access(self):
        """Autoriza exclusivamente el respaldo de una instancia registrada."""
        self.ensure_one()
        self._check_service_access()
        self.check_access('read')
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', self.xas_database_name or ''):
            raise UserError('La instancia no tiene un nombre de base válido.')
        if not managed_database_exists(self.env.cr, self.xas_database_name):
            raise UserError('La base de esta instancia ya no está disponible para respaldarla.')

    def action_download_database_backup(self):
        self._check_database_backup_access()
        return {
            'type': 'ir.actions.act_url',
            'url': '/tu-erp/admin/instances/%s/backup' % self.id,
            'target': 'download',
        }

    def action_open_instance(self):
        """Abre la instancia solamente cuando el cliente autorizó al técnico actual."""
        self.ensure_one()
        if not self.env.user.has_group('xas_tu_erp_administrator.group_xas_tuerp_support'):
            raise AccessError('Tu usuario no está designado como técnico de soporte.')
        if not self.xas_access_url:
            raise ValidationError('La cuenta todavía no tiene una URL de acceso configurada.')
        support_request = self.env['xas.tuerp.support.request'].search([
            ('xas_instance_id', '=', self.id),
            ('xas_support_user_id', '=', self.env.user.id),
            ('xas_state', 'in', ('authorized', 'in_progress')),
        ], order='xas_requested_at desc', limit=1)
        if not support_request:
            raise AccessError(
                'El cliente no tiene una solicitud de soporte vigente autorizada para tu usuario.'
            )
        wizard = self.env['xas.tuerp.instance.user.wizard'].create_for_instance(
            self, support_request,
        )
        return {
            'type': 'ir.actions.act_window',
            'name': 'Seleccionar usuario',
            'res_model': 'xas.tuerp.instance.user.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_view_support_requests(self):
        self.ensure_one()
        action = self.env.ref(
            'xas_tu_erp_administrator.action_xas_tuerp_support_request'
        ).read()[0]
        action['domain'] = [('xas_instance_id', '=', self.id)]
        action['context'] = {'default_xas_instance_id': self.id}
        return action

    @api.model
    def list_support_users(self, database_name):
        """Devuelve a la base cliente únicamente técnicos activos designados para soporte."""
        self._check_service_access()
        account = self.sudo().search([
            ('xas_database_name', '=', (database_name or '').strip().lower()),
        ], limit=1)
        if not account:
            raise ValidationError('La base no está registrada en Administración TU ERP.')
        group = self.env.ref('xas_tu_erp_administrator.group_xas_tuerp_support')
        users = self.env['res.users'].sudo().search([
            ('active', '=', True), ('share', '=', False), ('all_group_ids', 'in', group.id),
        ], order='name')
        return [{'id': user.id, 'name': user.name, 'login': user.login} for user in users]

    @api.model
    def request_support(self, database_name, values):
        """Registra el consentimiento del cliente y autoriza al técnico seleccionado."""
        self._check_service_access()
        account = self.sudo().search([
            ('xas_database_name', '=', (database_name or '').strip().lower()),
        ], limit=1)
        if not account:
            raise ValidationError('La base no está registrada en Administración TU ERP.')
        support_login = (values.get('support_login') or '').strip()
        support_user = self.env['res.users'].sudo().search([
            ('login', '=ilike', support_login),
            ('active', '=', True),
            ('share', '=', False),
        ], limit=1)
        if not support_user or not support_user.active or not support_user.has_group(
            'xas_tu_erp_administrator.group_xas_tuerp_support'
        ):
            raise ValidationError(
                'El técnico de soporte indicado no existe o no está habilitado.'
            )
        subject = (values.get('subject') or '').strip()
        description = (values.get('description') or '').strip()
        if not subject or not description:
            raise ValidationError('Indica el asunto y la descripción del soporte.')
        request = self.env['xas.tuerp.support.request'].sudo().create({
            'xas_instance_id': account.id,
            'xas_subject': subject,
            'xas_description': description,
            'xas_requested_by_name': (values.get('requested_by_name') or '').strip() or 'Cliente',
            'xas_requested_by_login': (values.get('requested_by_login') or '').strip(),
            'xas_support_user_id': support_user.id,
        })
        requester_login = (request.xas_requested_by_login or '').strip()
        requester_email = requester_login.lower() if '@' in requester_login else False
        requester_partner = self.env['res.partner']

        # El usuario pertenece a la base del cliente y normalmente no existe
        # como res.users en la base central. El correo es la identidad estable
        # para notificaciones; no se debe reutilizar un contacto solo porque su
        # nombre sea "Administrator" u otro nombre común.
        if requester_email:
            requester_partner = self.env['res.partner'].sudo().search([
                ('email', '=ilike', requester_email),
            ], limit=1)
        elif requester_login:
            requester_user = self.env['res.users'].sudo().search([
                ('login', '=ilike', requester_login),
            ], limit=1)
            requester_partner = requester_user.partner_id

        if not requester_partner:
            requester_partner = self.env['res.partner'].sudo().create({
                'name': request.xas_requested_by_name or requester_login or 'Cliente',
                'email': requester_email,
            })

        request.sudo().write({'xas_requester_partner_id': requester_partner.id})
        partner_ids = [requester_partner.id]
        if support_user.partner_id:
            partner_ids.append(support_user.partner_id.id)
        request.sudo().message_subscribe(partner_ids=list(set(partner_ids)))
        account.message_post(body=(
            'Solicitud de soporte creada por %(requester)s. Técnico autorizado: %(technician)s. '
            'Asunto: %(subject)s'
        ) % {
            'requester': request.xas_requested_by_name,
            'technician': support_user.name,
            'subject': request.xas_subject,
        })
        return {'id': request.id, 'state': request.xas_state}

    def _set_target_service_block(self, blocked, reason=''):
        """Aplica inmediatamente el bloqueo en la base cliente."""
        self.ensure_one()
        try:
            with Registry(self.xas_database_name).cursor() as cursor:
                target_env = api.Environment(cursor, SUPERUSER_ID, {})
                params = target_env['ir.config_parameter'].sudo()
                params.set_param('xas_tu_erp_base.service_blocked', bool(blocked))
                params.set_param('xas_tu_erp_base.service_block_reason', reason or '')
                params.set_param('xas_tu_erp_base.central_state', self.state)
                cursor.commit()
        except Exception as error:
            raise ValidationError(
                'No fue posible actualizar el bloqueo de la base cliente: %s' % error
            ) from error

    def action_suspend_instance(self):
        """Suspende la instancia y bloquea completamente las sesiones abiertas."""
        self.ensure_one()
        self._check_service_access()
        if self.state != 'active':
            raise ValidationError('Solamente se puede suspender una instancia activa.')
        reason = 'La instancia fue suspendida por el administrador de TU ERP.'
        self.write({'state': 'suspended'})
        self._set_target_service_block(True, reason)
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_reactivate_instance(self):
        """Reactiva una instancia suspendida y retira inmediatamente el bloqueo."""
        self.ensure_one()
        self._check_service_access()
        if self.state != 'suspended':
            raise ValidationError('Solamente se puede reactivar una instancia suspendida.')
        self.write({'state': 'active'})
        self._set_target_service_block(False)
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_open_database_delete_wizard(self):
        """Abre una confirmación reforzada antes de solicitar un borrado irreversible."""
        if len(self) != 1:
            raise ValidationError('Selecciona una sola instancia para eliminarla.')
        self.ensure_one()
        self._check_service_access()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Eliminar base de datos',
            'res_model': 'xas.tuerp.database.delete.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_xas_instance_id': self.id},
        }
