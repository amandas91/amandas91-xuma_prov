# Coder: Giovany Villarreal (giv@analytica.space)
"""Grabación aislada y transferencia explícita de definiciones, nunca datos de formularios."""
import hashlib
import re

from odoo import fields, models, Command, api, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError
from odoo.modules.registry import Registry
from odoo.http import request
from .agent import _customer_brand
from .tour_selectors import HELP_NEW_SELECTOR


class VisualKnowledgeTour(models.Model):
    _inherit = 'xas.ai.source'

    xas_full_recording_ready = fields.Boolean(compute='_compute_full_recording_ready',
        string='Grabación completa disponible', groups='base.group_system')

    def _is_current_full_recording(self, draft):
        self.ensure_one()
        return bool(draft and draft.name == self._recording_name() and draft.xas_recording_mode
            and not draft.xas_recording_single_step and draft.step_ids
            and draft.xas_recording_signature == self._recording_snapshot())

    @api.depends_context('uid')
    @api.depends('name', 'xas_question', 'xas_content', 'xas_tour_id', 'xas_tour_reset_revision')
    def _compute_full_recording_ready(self):
        for source in self:
            source.xas_full_recording_ready = False
        params = self.env['ir.config_parameter'].sudo()
        database = params.get_param('xas_as_ai_agent.tour_preview_database', '')
        if (not self.env.user.has_group('base.group_system')
                or self.env.cr.dbname != params.get_param('xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP')
                or not re.fullmatch(r'xas-tour-preview(?:-[a-z0-9-]+)?', database)):
            return
        self.env.cr.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,))
        if not self.env.cr.fetchone():
            return
        with Registry(database).cursor() as cursor:
            preview = api.Environment(cursor, SUPERUSER_ID, {})
            if preview['ir.config_parameter'].get_param('xas_as_ai_agent.is_tour_sandbox') != 'True':
                return
            for source in self.filtered(lambda record: isinstance(record.id, int)):
                draft = preview['web_tour.tour'].search([('name', '=', source._recording_name()),
                    ('xas_recording_mode', '=', True), ('xas_recording_single_step', '=', False)], limit=1)
                source.xas_full_recording_ready = source._is_current_full_recording(draft)

    def _recording_name(self):
        self.ensure_one()
        return 'xas_guided_draft_recording_%s_%s' % (self.id, self.env.uid)

    def _recording_snapshot(self):
        return hashlib.sha256((self._review_signature() + self._tour_digest()
            + ':' + str(self.xas_tour_reset_revision)).encode()).hexdigest()

    def action_record_tour(self):
        self._check_tour_editor()
        # El borrador anterior se conserva hasta importar una grabación válida.
        draft = self.env['web_tour.tour'].new({'name': self._recording_name(), 'custom': True,
            'url': '/tu_erp', 'xas_help_title': _customer_brand('Guiar: ' + self.name)[:120],
            'xas_recording_signature': self._recording_snapshot()})
        return draft._open_help_sandbox(recording=True)

    def action_import_recorded_tour(self):
        self._check_tour_editor()
        params = self.env['ir.config_parameter'].sudo()
        if self.env.cr.dbname != params.get_param('xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP'):
            raise AccessError('Importa la grabación desde la base administradora.')
        database = params.get_param('xas_as_ai_agent.tour_preview_database', '')
        if not re.fullmatch(r'xas-tour-preview(?:-[a-z0-9-]+)?', database):
            raise UserError('Configura primero la base aislada de pruebas.')
        with Registry(database).cursor() as cursor:
            preview = api.Environment(cursor, SUPERUSER_ID, {})
            if preview['ir.config_parameter'].get_param('xas_as_ai_agent.is_tour_sandbox') != 'True':
                raise AccessError('Sólo se pueden importar grabaciones desde la base de pruebas.')
            draft = preview['web_tour.tour'].search([('name', '=', self._recording_name()),
                ('xas_recording_mode', '=', True), ('xas_recording_single_step', '=', False)], limit=1)
            if not draft or not draft.step_ids:
                raise UserError('Primero graba los pasos y pulsa Guardar borrador en la base de pruebas.')
            if draft.xas_recording_signature != self._recording_snapshot():
                raise UserError('La pregunta, solución o recorrido cambiaron desde que abriste el grabador. '
                                'Vuelve a abrirlo para no reemplazar una revisión más reciente.')
            title = draft.xas_help_title
            steps = [{'trigger': s.trigger, 'content': s.content, 'run': s.run,
                'tooltip_position': s.tooltip_position, 'xas_target_model': s.xas_target_model or False}
                for s in draft.step_ids]
        return self._import_recorded_proposal(title, steps)


class VisualNativeTour(models.Model):
    _inherit = 'web_tour.tour'

    xas_recording_mode = fields.Boolean(readonly=True, copy=False)
    xas_recording_single_step = fields.Boolean(readonly=True, copy=False)
    xas_recording_signature = fields.Char(readonly=True, copy=False)
    xas_recording_nonce = fields.Char(readonly=True, copy=False)

    def action_save_visual_recording(self, title, steps, nonce):
        self.ensure_one()
        self.check_access('write')
        if (not self.env.cr.dbname.startswith('xas-tour-preview')
                or self.env.user.login != 'xas-tour-reviewer'
                or not self.env.user.has_group('base.group_system')
                or self.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.is_tour_sandbox') != 'True'
                or not self.xas_recording_mode
                or not nonce or nonce != self.xas_recording_nonce
                or not request or request.session.get('xas_help_preview') != self.name):
            raise AccessError('Abre una sesión de grabación desde la pregunta en administración.')
        expiry = request.session.get('xas_support_expires_at')
        if not expiry or fields.Datetime.to_datetime(expiry) <= fields.Datetime.now():
            raise AccessError('La sesión de grabación venció. Ábrela nuevamente desde administración.')
        if not isinstance(title, str):
            raise UserError('Escribe un título para el recorrido.')
        title = re.sub(r'\s+', ' ', _customer_brand(title)).strip()
        if not title or len(title) > 120:
            raise UserError('Escribe un título de hasta 120 caracteres.')
        self._validate_help_steps(steps)
        if self.xas_recording_single_step and len(steps) != 1:
            raise UserError('Graba exactamente un control para corregir este paso.')
        for step in steps:
            selector = step['trigger']
            if selector not in ('.o_list_button_add', '.o-kanban-button-new', HELP_NEW_SELECTOR) and not re.fullmatch(
                    r'(?:\.modern_sidebar_item\[data-menu="[a-zA-Z0-9_.]+"\]|'
                    r'\[data-menu-xmlid="[a-zA-Z0-9_.]+"\]|'
                    r'\.o_form_view \.o_field_widget\[name="[a-zA-Z0-9_]+"\])', selector):
                raise UserError('La grabación incluye un control no compatible. Retíralo antes de guardar.')
        candidate = self.new({'step_ids': [Command.create(dict(step, sequence=i * 10))
                                         for i, step in enumerate(steps, 1)]})
        candidate._check_sandbox_controls(self.env, single_step=self.xas_recording_single_step)
        self.write({'xas_help_title': title, 'step_ids': [Command.clear()] + [
            Command.create(dict(step, sequence=i * 10)) for i, step in enumerate(steps, 1)]})
        return True
