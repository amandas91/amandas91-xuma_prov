"""Client-bound premium redemption. No admin credentials or code catalogue exposed."""
from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError
from odoo.modules.registry import Registry


class PremiumAccess(models.TransientModel):
    _name = 'xas.tuerp.premium.access'
    _description = 'Activar código premium'
    terms = fields.Char(readonly=True)
    reviewed_code = fields.Char(readonly=True)
    code = fields.Char('Código de acceso', required=True)
    accept_conditions = fields.Boolean('Acepto las condiciones de uso diario')
    replacement_warning = fields.Html('Aviso sobre tu plan actual', readonly=True, sanitize=True)
    accept_replacement = fields.Boolean('Entiendo que mis días actuales no se acumulan')
    summary = fields.Html('Mi promoción', readonly=True, sanitize=True)

    @api.model
    def default_get(self, names):
        vals = super().default_get(names)
        if self.env.user.has_group('base.group_system'):
            with self._central_cursor() as cr:
                central = api.Environment(cr, SUPERUSER_ID, {})
                use = central['xas.tuerp.premium.use'].search([('instance_id.xas_database_name', '=', self.env.cr.dbname)], limit=1)
                if (use and use.state == 'active' and use.remaining_days > 0
                        and use.instance_id.xas_plan_id == use.plan_id
                        and use.instance_id.xas_subscription_end == use.expires_on):
                    vals['summary'] = self._active_access_summary(use)
        return vals

    def _active_access_summary(self, use):
        from markupsafe import Markup, escape
        from odoo.tools.misc import format_date
        return Markup(
            '<article class="xas_premium_offer">'
            '<header class="xas_premium_offer_hero">'
            '<span class="xas_premium_offer_badge">SU ACCESO PREMIUM ESTÁ ACTIVO</span>'
            '<h2>%s</h2><p>Su base ya cuenta con los beneficios de este plan.</p>'
            '<div class="xas_premium_offer_duration"><strong>%s</strong><span>días restantes</span></div>'
            '</header><dl class="xas_premium_offer_details">'
            '<div><dt class="xas_premium_offer_label">FECHA DE ACTIVACIÓN</dt><dd><strong>%s</strong></dd></div>'
            '<div><dt class="xas_premium_offer_label">VIGENTE HASTA</dt><dd><strong>%s</strong></dd></div>'
            '</dl></article>'
        ) % (escape(use.plan_id.name), use.remaining_days,
             escape(format_date(self.env, use.activated_on, date_format='long')),
             escape(format_date(self.env, use.expires_on, date_format='long')))

    def _central_cursor(self):
        database = self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db') or 'ADMIN_TU_ERP'
        return Registry(database).cursor()

    def action_review(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo el administrador puede consultar el código.')
        from markupsafe import Markup, escape
        with self._central_cursor() as cr:
            central = api.Environment(cr, SUPERUSER_ID, {})
            rec = central['xas.tuerp.premium.code'].search([('code', '=', (self.code or '').strip().upper())], limit=1)
            if not rec:
                raise UserError('El código no existe o no está disponible.')
            instance, preview = rec._redemption_preview(self.env.cr.dbname)
            warning = False
            if preview['remaining']:
                warning = Markup('<h2>¡Atención! Tus días actuales no se acumulan</h2><p>Tu plan <b>%s</b> tiene <b>%s días restantes</b>, hasta el <b>%s</b>.</p><p>Si activas este código ahora, reemplazará tu plan: esos días <b>no se suman, no se guardan y no se recuperan</b>. El nuevo acceso comienza hoy por <b>%s días</b>, sujeto a las condiciones de la promoción.</p><p><b>Te recomendamos esperar a que termine tu plan pagado o a los últimos días para aprovecharlo.</b> El código sólo se puede canjear hasta el <b>%s</b>; revisa esa fecha antes de esperar.</p>') % (escape(preview['current_plan']), preview['remaining'], escape(preview['current_end']), rec.duration_days, escape(str(rec.valid_until)))
            self.write({'replacement_warning': warning, 'accept_replacement': False, 'terms': preview['terms'], 'reviewed_code': rec.code, 'accept_conditions': False,
                'summary': self._promotion_summary(rec)})
        action = self.env['ir.actions.actions']._for_xml_id('xas_tu_erp_base.action_premium_access')
        action.update(name='Confirmar mi acceso premium', res_id=self.id)
        return action

    def _promotion_summary(self, code):
        from markupsafe import Markup, escape
        from odoo.tools.misc import format_date
        penalty = ('Se descuentan %s días adicionales por cada día sin inicio de sesión.' % code.penalty_days
                   if code.penalty_days else 'Esta promoción no tiene penalización adicional por inactividad.')
        return Markup(
            '<div class="xas_premium_offer">'
            '<div class="xas_premium_offer_hero">'
            '<span class="xas_premium_offer_badge">TU ERP · TU NUEVO PLAN</span>'
            '<h2>%s</h2><p>Más posibilidades para tu negocio</p>'
            '<div class="xas_premium_offer_duration"><strong>%s</strong><span>días de acceso premium</span></div>'
            '<p>Tu acceso comienza cuando lo actives.</p></div>'
            '<div class="xas_premium_offer_details">'
            '<div><span class="xas_premium_offer_label">FECHA LÍMITE DE CANJE</span><strong>%s</strong></div>'
            '<div><span class="xas_premium_offer_label">USO DIARIO Y PENALIZACIÓN</span><p>%s</p></div>'
            '<div class="xas_premium_offer_tip"><b>El primer día está protegido.</b> '
            'El día de activación está exento. Cualquier usuario que inicie sesión evita la penalización de ese día. '
            'Recibirás los detalles en el correo de registro de tu base.</div>'
            '</div></div>'
        ) % (escape(code.plan_id.name), code.duration_days,
             escape(format_date(self.env, code.valid_until, date_format='long')), escape(penalty))

    def action_back_to_code(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo el administrador puede consultar el código.')
        # Discard the previous quote and consent before allowing a new lookup.
        # Keep the required input available for editing without creating a new wizard.
        self.write({'terms': False, 'reviewed_code': False, 'summary': False,
                    'replacement_warning': False, 'accept_conditions': False,
                    'accept_replacement': False})
        action = self.env['ir.actions.actions']._for_xml_id('xas_tu_erp_base.action_premium_access')
        action.update(name='Canjea un código', res_id=self.id)
        return action

    def action_redeem(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo el administrador de tu base puede activar el plan.')
        if not self.terms or (self.code or '').strip().upper() != self.reviewed_code:
            raise UserError('Consulta primero las condiciones de este código.')
        if not self.accept_conditions:
            raise UserError('Confirma las condiciones antes de activar. Consulta los días y la penalización con quien te entregó el código.')
        with self._central_cursor() as cr:
            central = api.Environment(cr, SUPERUSER_ID, {})
            result = central['xas.tuerp.premium.code']._redeem(self.env.cr.dbname, self.code, self.terms, self.accept_replacement)
            cr.commit()
        self.env['xas.user.connection'].sync_central_service_status()
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': '¡Tu acceso premium está activo!', 'message': '%s · %s días · Vence %s. Enviamos las condiciones al correo de registro.' % (result['plan'], result['remaining'], result['expires']),
            'type': 'success', 'sticky': True, 'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}


class PremiumPreferences(models.Model):
    _inherit = 'res.users'

    def action_open_premium_access(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo el administrador de tu base puede activar el plan.')
        return self.env['ir.actions.actions']._for_xml_id('xas_tu_erp_base.action_premium_access')
