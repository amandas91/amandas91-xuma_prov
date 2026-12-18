"""Central promotion accounting; customer experience belongs to TU ERP Base."""
import hashlib
import logging
import re
import secrets
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from markupsafe import Markup, escape
from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import ValidationError
from odoo.modules.registry import Registry

_logger = logging.getLogger(__name__)
TZ = ZoneInfo('America/Mexico_City')
CODE_ALREADY_USED = 'Este código ya fue utilizado anteriormente. Por favor, intente con un código diferente.'

def today():
    return datetime.now(TZ).date()

class PremiumCode(models.Model):
    _name = 'xas.tuerp.premium.code'
    _description = 'Código premium TU ERP'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _rec_name = 'code'
    code = fields.Char('Código', required=True, copy=False, default=lambda self: secrets.token_hex(6).upper(), index=True, tracking=True)
    active = fields.Boolean('Activo', default=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Borrador'), ('confirmed', 'Confirmado'), ('cancelled', 'Cancelado'),
    ], string='Estado', default='draft', required=True, copy=False, tracking=True, index=True)
    plan_id = fields.Many2one('xas.tuerp.subscription.plan', string='Plan', required=True, ondelete='restrict', tracking=True)
    valid_from = fields.Date('Disponible desde', required=True, default=lambda self: today(), tracking=True)
    valid_until = fields.Date('Canjear hasta', required=True, tracking=True)
    duration_days = fields.Integer('Días de acceso', required=True, default=90, tracking=True)
    penalty_days = fields.Integer('Penalización diaria', required=True, default=2, tracking=True, help='Días adicionales al transcurso normal por cada día sin inicio de sesión. Cero desactiva la penalización.')
    max_uses = fields.Integer('Máximo de bases', required=True, default=1, tracking=True)
    use_ids = fields.One2many('xas.tuerp.premium.use', 'code_id', string='Canjes')
    use_count = fields.Integer('Usos', compute='_compute_uses')
    remaining_uses = fields.Integer('Usos disponibles', compute='_compute_uses')
    _unique_code = models.Constraint('UNIQUE(code)', 'Este código ya existe.')

    @api.depends('use_ids', 'max_uses')
    def _compute_uses(self):
        for rec in self:
            rec.use_count = len(rec.use_ids)
            rec.remaining_uses = max(0, rec.max_uses - rec.use_count)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('state', 'draft')
            if vals['state'] != 'draft':
                raise ValidationError('Los códigos deben crearse en borrador y confirmarse después.')
            if 'code' in vals:
                vals['code'] = (vals['code'] or '').strip().upper()
        return super().create(vals_list)

    def write(self, vals):
        self._lock_lifecycle()
        conditions = {'code', 'plan_id', 'active', 'valid_from', 'valid_until',
                      'duration_days', 'penalty_days', 'max_uses'}
        if conditions.intersection(vals) and any(rec.state != 'draft' for rec in self):
            raise ValidationError('Sólo puedes editar códigos en borrador. Crea otro código para ofrecer condiciones diferentes.')
        if 'state' in vals:
            for rec in self:
                if vals['state'] == rec.state:
                    continue
                allowed = {'draft': {'confirmed', 'cancelled'}, 'confirmed': {'cancelled'}, 'cancelled': set()}
                if vals['state'] not in allowed[rec.state]:
                    raise ValidationError('Un código confirmado o cancelado no puede volver a borrador.')
                if vals['state'] == 'confirmed':
                    if not vals.get('active', rec.active) or not self.env['xas.tuerp.subscription.plan'].browse(vals.get('plan_id', rec.plan_id.id)).active:
                        raise ValidationError('Activa el código y selecciona un plan activo antes de confirmar.')
                    rec._check_conditions()
        if self.mapped('use_ids') and set(vals) & {'code', 'plan_id', 'duration_days', 'penalty_days'}:
            raise ValidationError('El código ya tiene canjes. Crea otro para cambiar sus condiciones.')
        if 'code' in vals:
            vals['code'] = (vals['code'] or '').strip().upper()
        return super().write(vals)

    def _lock_lifecycle(self):
        # Share the redemption row lock so cancellation and edits cannot race a canje.
        if self.ids:
            self.env.cr.execute('SELECT id FROM xas_tuerp_premium_code WHERE id IN %s ORDER BY id FOR UPDATE', [tuple(self.ids)])
            self.invalidate_recordset()

    def action_confirm(self):
        if any(rec.state != 'draft' for rec in self):
            raise ValidationError('Sólo puedes confirmar códigos en borrador.')
        return self.write({'state': 'confirmed'})

    def action_cancel(self):
        return self.write({'state': 'cancelled'})

    @api.constrains('code', 'duration_days', 'penalty_days', 'max_uses', 'valid_from', 'valid_until')
    def _check_conditions(self):
        for rec in self:
            if not re.fullmatch(r'[A-Z0-9_-]{4,64}', rec.code or ''):
                raise ValidationError('Usa entre 4 y 64 letras, números, guiones o guiones bajos.')
            if rec.duration_days < 1 or rec.penalty_days < 0 or rec.max_uses < max(1, len(rec.use_ids)):
                raise ValidationError('La duración y máximo deben ser positivos; la penalización no puede ser negativa ni el máximo menor a los canjes existentes.')
            if rec.valid_until < rec.valid_from:
                raise ValidationError('Revisa las fechas de disponibilidad.')

    def unlink(self):
        self._lock_lifecycle()
        if any(rec.state != 'draft' for rec in self):
            raise ValidationError('Sólo puedes eliminar códigos en borrador. Conserva los demás para consultar su historial.')
        if self.mapped('use_ids'):
            raise ValidationError('Archiva el código para conservar su historial.')
        return super().unlink()

    def action_send_premium_email(self):
        self.ensure_one()
        self.check_access('read')
        if self.state != 'confirmed':
            raise ValidationError('Confirma el código antes de compartirlo por correo.')
        template = self.env.ref('xas_tu_erp_administrator.mail_template_premium_invitation')
        return {
            'type': 'ir.actions.act_window', 'name': 'Enviar código premium por correo',
            'res_model': 'mail.compose.message', 'view_mode': 'form', 'views': [(False, 'form')], 'target': 'new',
            'context': {'default_model': self._name, 'default_res_ids': self.ids,
                        'default_composition_mode': 'comment', 'default_template_id': template.id,
                        'default_partner_ids': [], 'force_email': True},
        }

    def _terms(self):
        self.ensure_one()
        data = '%s|%s|%s|%s|%s|%s' % (self.id, self.plan_id.id, self.duration_days, self.penalty_days, self.valid_from, self.valid_until)
        return hashlib.sha256(data.encode()).hexdigest()

    def _redemption_preview(self, database):
        self.ensure_one()
        day = today()
        instance = self.env['xas.tuerp.customer.instance'].search([('xas_database_name', '=', database)], limit=1)
        if not instance or not instance.active or instance.state != 'active':
            raise ValidationError('Esta base no está activa en TU ERP.')
        if self.env['xas.tuerp.premium.use'].search_count([('code_id', '=', self.id), ('instance_id', '=', instance.id)], limit=1):
            raise ValidationError(CODE_ALREADY_USED)
        if self.state != 'confirmed' or not self.active or not self.plan_id.active or not self.valid_from <= day <= self.valid_until:
            raise ValidationError('El código no está vigente o el plan ya no está disponible.')
        current = instance.xas_plan_id
        expired = bool(instance.xas_subscription_end and instance.xas_subscription_end < day)
        level = current.xas_level if current and not expired else 0
        if self.plan_id.xas_level <= level:
            raise ValidationError('Para activar este código, el plan asociado debe ser superior al que tiene actualmente. Los códigos promocionales no son acumulables y sus días de vigencia no se suman entre sí. Si dispone de otro código que cumpla esta condición, puede ingresarlo para consultar sus beneficios.')
        if instance.xas_auto_renew and instance.xas_mp_preapproval_id:
            raise ValidationError('Tu plan tiene una renovación automática vinculada a Mercado Pago. Cancélala desde Actualizar plan antes de canjear un código para evitar nuevos cargos.')
        remaining = max(0, (instance.xas_subscription_end - day).days + 1) if instance.xas_subscription_end and level > 0 else 0
        snapshot = '%s|%s|%s|%s|%s|%s|%s' % (self._terms(), instance.id, current.id, instance.xas_subscription_end, instance.xas_subscription_state, instance.xas_auto_renew, day)
        return instance, {'terms': hashlib.sha256(snapshot.encode()).hexdigest(), 'remaining': remaining,
                          'current_plan': current.name or 'Inicial', 'current_end': str(instance.xas_subscription_end or '')}

    @api.model
    def _redeem(self, database, text, terms, accept_replacement=False):
        rec = self.search([('code', '=', (text or '').strip().upper())], limit=1)
        if not rec:
            raise ValidationError('El código no existe o no está disponible.')
        self.env.cr.execute('SELECT id FROM xas_tuerp_premium_code WHERE id=%s FOR UPDATE', [rec.id])
        # Mutate the locked row so repeatable-read contenders retry instead of using an old count.
        self.env.cr.execute('UPDATE xas_tuerp_premium_code SET write_date=NOW() WHERE id=%s', [rec.id])
        rec.invalidate_recordset()
        instance = self.env['xas.tuerp.customer.instance'].search([('xas_database_name', '=', database)], limit=1)
        if not instance:
            raise ValidationError('Esta base no está activa en TU ERP.')
        self.env.cr.execute('SELECT id FROM xas_tuerp_customer_instance WHERE id=%s FOR UPDATE', [instance.id])
        instance.invalidate_recordset()
        instance, preview = rec._redemption_preview(database)
        if terms != preview['terms']:
            raise ValidationError('Tu plan o las condiciones cambiaron. Consulta de nuevo el código antes de aceptarlo.')
        if preview['remaining'] and not accept_replacement:
            raise ValidationError('Confirma que entiendes que los %s días de tu plan actual no se acumularán al código. Puedes esperar a que termine tu plan antes de canjearlo.' % preview['remaining'])
        day = today()
        uses = self.env['xas.tuerp.premium.use']
        uses.search([('instance_id', '=', instance.id), ('state', '=', 'active'), ('expires_on', '<', day)]).write({'state': 'expired'})
        if uses.search_count([('code_id', '=', rec.id), ('instance_id', '=', instance.id)]):
            raise ValidationError(CODE_ALREADY_USED)
        if uses.search_count([('code_id', '=', rec.id)]) >= rec.max_uses:
            raise ValidationError('Este código alcanzó su máximo de usos.')
        uses.search([('instance_id', '=', instance.id), ('state', '=', 'active')]).write({'state': 'superseded'})
        use = uses.create({'code_id': rec.id, 'instance_id': instance.id, 'plan_id': rec.plan_id.id,
            'activated_on': day, 'expires_on': day + timedelta(days=rec.duration_days - 1),
            'duration_days': rec.duration_days, 'penalty_days': rec.penalty_days, 'last_checked_on': day})
        instance.with_context(premium_internal=True).write({'xas_plan_id': rec.plan_id.id,
            'xas_subscription_state': 'active', 'xas_subscription_start': day,
            'xas_subscription_end': use.expires_on, 'xas_ads_removed': True, 'xas_renewal_required': False})
        use._notify('¡Tu código premium está activo!', 'Activaste %s por %s días. La penalización es de %s días adicionales por cada día sin inicio de sesión. El día de activación está exento.' % (rec.plan_id.name, rec.duration_days, rec.penalty_days), activation=True)
        return use._summary()

class PremiumUse(models.Model):
    _name = 'xas.tuerp.premium.use'
    _description = 'Canje premium por base'
    _order = 'id desc'
    _rec_name = 'instance_id'
    code_id = fields.Many2one('xas.tuerp.premium.code', string='Código', required=True, ondelete='restrict')
    instance_id = fields.Many2one('xas.tuerp.customer.instance', string='Base', required=True, ondelete='restrict')
    plan_id = fields.Many2one('xas.tuerp.subscription.plan', string='Plan otorgado', required=True, ondelete='restrict')
    activated_on = fields.Date('Activación', required=True)
    expires_on = fields.Date('Vigente hasta', required=True)
    duration_days = fields.Integer('Días originales')
    penalty_days = fields.Integer('Penalización diaria')
    last_checked_on = fields.Date('Último día comprobado')
    last_error = fields.Text('Pendiente de revisión', readonly=True)
    state = fields.Selection([('active', 'Activo'), ('expired', 'Finalizado'), ('superseded', 'Sustituido por otro plan')], default='active', required=True, string='Estado')
    remaining_days = fields.Integer('Días restantes', compute='_compute_remaining')
    check_ids = fields.One2many('xas.tuerp.premium.check', 'use_id', string='Revisión diaria')
    _unique_base = models.Constraint('UNIQUE(code_id, instance_id)', 'Un código sólo puede canjearse una vez por base.')

    def _compute_remaining(self):
        for rec in self:
            rec.remaining_days = max(0, (rec.expires_on - today()).days + 1) if rec.state == 'active' else 0

    def _summary(self):
        self.ensure_one()
        return {'code': self.code_id.code, 'plan': self.plan_id.name, 'expires': str(self.expires_on), 'remaining': self.remaining_days, 'penalty': self.penalty_days, 'state': self.state}

    def _notification_body(self, subject, message, activation=False):
        from urllib.parse import urlsplit
        from odoo.tools.misc import format_date
        self.ensure_one()
        url = self.instance_id.xas_access_url or ''
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in ('https', 'http') or not parsed.netloc:
                url = False
        except ValueError:
            url = False
        return self.env['ir.qweb']._render('xas_tu_erp_administrator.premium_notification_email', {
            'use': self, 'subject': subject, 'message': message, 'activation': activation,
            'access_url': url,
            'date_label': lambda day: format_date(self.env, day, lang_code='es_MX', date_format='long'),
        })

    def _notify(self, subject, message, activation=False):
        self.ensure_one()
        if not self.instance_id.xas_email:
            raise ValidationError('La base no tiene correo de registro. Actualízalo antes de activar el código.')
        body = self._notification_body(subject, message, activation=activation)
        self.env['mail.mail'].sudo().create({'subject': subject, 'email_to': self.instance_id.xas_email,
            'email_from': self.env.company.partner_id.email_formatted or self.env.user.email_formatted, 'body_html': body, 'auto_delete': False})

    @api.model
    def _cron_check(self):
        now = datetime.now(TZ)
        if now.time() < time(23, 55):
            return
        # Evaluate complete calendar days; logins after 23:55 must also count.
        target = now.date() - timedelta(days=1)
        for use in self.search([('state', '=', 'active')], order='id'):
            try:
                with self.env.cr.savepoint():
                    use._check_until(target)
            except Exception as error:
                use.last_error = str(error)[:500]
                _logger.exception('No se pudo verificar el canje %s; no se penaliza sin evidencia.', use.id)

    def _check_until(self, target):
        self.ensure_one()
        self.env.cr.execute('SELECT id FROM xas_tuerp_premium_use WHERE id=%s FOR UPDATE', [self.id])
        self.invalidate_recordset()
        if self.state != 'active':
            return
        instance = self.instance_id
        if instance.xas_plan_id != self.plan_id or instance.xas_subscription_end != self.expires_on:
            self.state = 'superseded'
            return
        self.last_error = False
        day = self.last_checked_on + timedelta(days=1)
        while day <= min(target, self.expires_on):
            if day < today() - timedelta(days=29):
                raise ValidationError('El historial de accesos ya no cubre este día; requiere revisión manual.')
            start = datetime.combine(day, time.min, TZ).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
            end = datetime.combine(day + timedelta(days=1), time.min, TZ).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
            with Registry(instance.xas_database_name).cursor() as cursor:
                client = api.Environment(cursor, SUPERUSER_ID, {})
                used = bool(client['xas.user.connection'].search_count([('xas_connection_date', '>=', start), ('xas_connection_date', '<', end)], limit=1))
            deducted = min(self.penalty_days, max(0, (self.expires_on - today()).days + 1)) if not used else 0
            if deducted:
                self.expires_on -= timedelta(days=deducted)
                instance.with_context(premium_internal=True).write({'xas_subscription_end': self.expires_on})
            self.env['xas.tuerp.premium.check'].create({'use_id': self.id, 'day': day, 'had_login': used, 'deducted_days': deducted, 'expires_on': self.expires_on})
            self.last_checked_on = day
            if deducted:
                self._notify('Tu plan recibió un ajuste por inactividad', 'No se registró un inicio de sesión el %s. Descontamos %s días adicionales de tu promoción.' % (day, deducted))
            day += timedelta(days=1)
        if self.expires_on < today():
            self.state = 'expired'
            instance._expire_subscription_if_needed()

class PremiumCheck(models.Model):
    _name = 'xas.tuerp.premium.check'
    _description = 'Comprobación diaria de promoción'
    _order = 'day desc'
    use_id = fields.Many2one('xas.tuerp.premium.use', required=True, ondelete='restrict')
    day = fields.Date('Día comprobado', required=True)
    had_login = fields.Boolean('Hubo inicio de sesión')
    deducted_days = fields.Integer('Días descontados')
    expires_on = fields.Date('Vencimiento resultante')
    _unique_day = models.Constraint('UNIQUE(use_id, day)', 'El día ya fue comprobado.')


class PremiumInstance(models.Model):
    _inherit = 'xas.tuerp.customer.instance'

    def write(self, vals):
        # A paid renewal or manual subscription change immediately ends promotion penalties.
        if not self.env.context.get('premium_internal') and set(vals) & {'xas_plan_id', 'xas_subscription_start', 'xas_subscription_end', 'xas_auto_renew'}:
            for use in self.env['xas.tuerp.premium.use'].sudo().search([('instance_id', 'in', self.ids), ('state', '=', 'active')]):
                changed = any(vals[key] != (use.instance_id[key].id if key == 'xas_plan_id' else use.instance_id[key]) for key in vals if key in ('xas_plan_id', 'xas_subscription_start', 'xas_subscription_end', 'xas_auto_renew'))
                if changed:
                    use.state = 'expired' if use.expires_on < today() else 'superseded'
        return super().write(vals)
