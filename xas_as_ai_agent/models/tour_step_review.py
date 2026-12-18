# Coder: Giovany Villarreal (giv@analytica.space)
"""Propuestas editables separadas del recorrido publicado y revisión humana por paso."""
import json
import hashlib
import re
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from .guided_tour import KnowledgeTour
from .tour_selectors import HELP_NEW_SELECTOR
from odoo import SUPERUSER_ID
from odoo.modules.registry import Registry

STEP_FIELDS = {'xas_sequence', 'xas_trigger', 'xas_content', 'xas_run', 'xas_position', 'xas_model'}
PROTECTED = {'xas_auto_state', 'xas_auto_message', 'xas_auto_checked_at', 'xas_checked_by', 'xas_checked_at'}


class TourProposalStep(models.Model):
    _name = 'xas.ai.tour.proposal.step'
    _description = 'Paso propuesto de recorrido TU ERP'
    _order = 'xas_sequence, id'
    _rec_name = 'xas_content'

    xas_source_id = fields.Many2one('xas.ai.source', required=True, ondelete='cascade', readonly=True)
    xas_sequence = fields.Integer(string='Orden', default=10)
    xas_content = fields.Text(string='Instrucción', required=True)
    xas_trigger = fields.Char(string='Control / selector', required=True)
    xas_run = fields.Selection([('click', 'Clic'), ('edit', 'Revisar campo')], string='Interacción', default='click', required=True)
    xas_position = fields.Selection([(p, l) for p, l in [('top', 'Arriba'), ('bottom', 'Abajo'), ('left', 'Izquierda'), ('right', 'Derecha')]], default='bottom', string='Posición', required=True)
    xas_model = fields.Char(string='Modelo del formulario')
    xas_auto_state = fields.Selection([('pending', 'Sin comprobar'), ('passed', 'Correcto en demo'), ('failed', 'Requiere corrección')],
        string='Resultado automático', default='pending', readonly=True)
    xas_auto_message = fields.Text(string='Detalle de comprobación', readonly=True)
    xas_auto_checked_at = fields.Datetime(string='Última comprobación', readonly=True)
    xas_human_validated = fields.Boolean(string='Validado por persona')
    xas_checked_by = fields.Many2one('res.users', string='Revisado por', readonly=True)
    xas_checked_at = fields.Datetime(string='Fecha de revisión', readonly=True)

    def _payload(self):
        self.ensure_one()
        return {'trigger': self.xas_trigger, 'content': self.xas_content, 'run': self.xas_run,
            'tooltip_position': self.xas_position, 'xas_target_model': self.xas_model or ''}

    def _correction_identity(self):
        self.ensure_one()
        self.check_access('write')
        source = self.xas_source_id
        source._check_tour_editor()
        name = 'xas_guided_draft_step_%s_%s_%s' % (source.id, self.id, self.env.uid)
        signature = hashlib.sha256(json.dumps([source._recording_snapshot(),
            [(row.id, row.xas_sequence, row._payload()) for row in source.xas_tour_proposal_step_ids]],
            ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        return name, signature

    def action_record_correction(self):
        name, signature = self._correction_identity()
        draft = self.env['web_tour.tour'].new({'name': name, 'custom': True, 'url': '/tu_erp',
            'xas_help_title': 'Corregir: ' + self.xas_content[:100],
            'xas_recording_signature': signature, 'xas_recording_single_step': True})
        return draft._open_help_sandbox(recording=True)

    def action_apply_correction(self):
        self.ensure_one()
        self.xas_source_id._check_tour_editor()
        self.env.cr.execute('SELECT id FROM xas_ai_source WHERE id=%s FOR UPDATE', (self.xas_source_id.id,))
        self.invalidate_recordset()
        name, signature = self._correction_identity()
        params = self.env['ir.config_parameter'].sudo()
        if self.env.cr.dbname != params.get_param('xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP'):
            raise AccessError('Aplica la corrección desde la base administradora.')
        database = params.get_param('xas_as_ai_agent.tour_preview_database', '')
        if not re.fullmatch(r'xas-tour-preview(?:-[a-z0-9-]+)?', database):
            raise UserError('Configura la base aislada de pruebas.')
        with Registry(database).cursor() as cursor:
            preview = api.Environment(cursor, SUPERUSER_ID, {})
            if preview['ir.config_parameter'].get_param('xas_as_ai_agent.is_tour_sandbox') != 'True':
                raise AccessError('La corrección sólo puede venir de la demo aislada.')
            draft = preview['web_tour.tour'].search([('name', '=', name), ('xas_recording_mode', '=', True),
                ('xas_recording_single_step', '=', True)], limit=1)
            if not draft or len(draft.step_ids) != 1:
                raise UserError('Graba y guarda un único control en la demo antes de aplicar la corrección.')
            if draft.xas_recording_signature != signature:
                raise UserError('Los pasos cambiaron desde que abriste el grabador. Abre una nueva corrección.')
            draft._check_sandbox_controls(preview, single_step=True)
            step = draft.step_ids
            values = {'xas_trigger': step.trigger, 'xas_content': step.content, 'xas_run': step.run,
                'xas_position': step.tooltip_position, 'xas_model': step.xas_target_model}
        self.env['web_tour.tour']._validate_help_steps([{'trigger': values['xas_trigger'],
            'content': values['xas_content'], 'run': values['xas_run'], 'tooltip_position': values['xas_position']}])
        self.write(values)
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if PROTECTED & vals.keys() or vals.get('xas_human_validated'):
                raise AccessError('Crea el paso y revísalo antes de validarlo; no se pueden asignar resultados automáticos.')
        records = super().create(vals_list)
        records.xas_source_id._proposal_edited()
        return records

    def write(self, vals):
        if PROTECTED & vals.keys() or 'xas_source_id' in vals:
            raise AccessError('Los resultados y el responsable de revisión se asignan por el sistema.')
        if STEP_FIELDS & vals.keys():
            if vals.get('xas_human_validated'):
                raise UserError('Guarda la modificación y luego valida el paso.')
            vals = dict(vals, xas_human_validated=False, xas_checked_by=False, xas_checked_at=False,
                xas_auto_state='pending', xas_auto_message='Paso modificado: requiere nueva comprobación.', xas_auto_checked_at=False)
        elif 'xas_human_validated' in vals:
            vals = dict(vals, xas_checked_by=self.env.uid if vals['xas_human_validated'] else False,
                xas_checked_at=fields.Datetime.now() if vals['xas_human_validated'] else False)
        result = super().write(vals)
        if STEP_FIELDS & vals.keys():
            self.xas_source_id._proposal_edited()
        elif 'xas_human_validated' in vals:
            self.xas_source_id._reset_tour_review()
        return result

    def unlink(self):
        sources = self.xas_source_id
        result = super().unlink()
        sources._proposal_edited()
        return result


class ReviewedTourSource(models.Model):
    _inherit = 'xas.ai.source'

    xas_tour_proposal_step_ids = fields.One2many('xas.ai.tour.proposal.step', 'xas_source_id', string='Pasos propuestos')
    xas_tour_proposal_title = fields.Char(string='Título de la propuesta', groups='base.group_system')
    xas_tour_reset_revision = fields.Integer(default=0, copy=False, readonly=True)

    def _import_recorded_proposal(self, title, steps):
        """Importar conserva una propuesta; no acredita su validez funcional."""
        self._check_tour_editor()
        self.env.cr.execute('SELECT pg_try_advisory_xact_lock(hashtext(%s))', ('xas-tour-source:%s' % self.id,))
        if not self.env.cr.fetchone()[0]:
            raise UserError('El recorrido se está preparando. Espera a que termine antes de importar.')
        self.env.cr.execute('SELECT id FROM xas_ai_source WHERE id=%s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        if not isinstance(title, str) or not title.strip() or len(title) > 120:
            raise UserError('Escribe un título descriptivo de hasta 120 caracteres.')
        self.env['web_tour.tour']._validate_help_steps(steps)
        for step in steps:
            selector = step['trigger']
            if selector not in ('.o_list_button_add', '.o-kanban-button-new', HELP_NEW_SELECTOR) and not re.fullmatch(
                    r'(?:\.modern_sidebar_item\[data-menu="[a-zA-Z0-9_.]+"\]|'
                    r'\[data-menu-xmlid="[a-zA-Z0-9_.]+"\]|'
                    r'\.o_form_view \.o_field_widget\[name="[a-zA-Z0-9_]+"\])', selector):
                raise UserError('La grabación incluye un control no compatible. Retíralo antes de importar.')
        self._review_sync_proposal(title, steps)
        for row in self.xas_tour_proposal_step_ids:
            super(TourProposalStep, row).write({'xas_auto_state': 'pending',
                'xas_auto_message': 'Paso importado: pendiente de comprobación.', 'xas_auto_checked_at': False,
                'xas_human_validated': False, 'xas_checked_by': False, 'xas_checked_at': False})
        self._reset_tour_review()
        super(KnowledgeTour, self).write({'xas_tour_generation': 'done', 'xas_tour_resume': False,
            'xas_tour_retry_at': False, 'xas_tour_retry_count': 0, 'xas_tour_wait_message': False,
            'xas_tour_browser_state': False, 'xas_tour_browser_payload': False,
            'xas_tour_browser_snapshot': False, 'xas_tour_browser_signature': False,
            'xas_tour_browser_report': False, 'xas_tour_browser_started': False,
            'xas_tour_browser_finished': False, 'xas_tour_browser_attempts': 0})
        try:
            self._validate_tour_candidate(steps)
        except UserError as error:
            result = self._fail_tour_generation(str(error), {'title': title, 'steps': steps})
            result['params']['title'] = 'Grabación importada: requiere corrección'
            result['params']['message'] = ('Se conservaron todos los pasos como propuesta editable. '
                'La comprobación detectó: %s. Corrige la fila señalada y vuelve a validar. '
                'No se aprobó ni publicó el recorrido.' % error)[:4000]
            return result
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': 'Grabación importada', 'message': 'Los pasos están en la tabla de revisión. '
                'Valídalos automáticamente y pruébalos manualmente antes de aprobar. No se publicó nada.',
            'type': 'info', 'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}

    def action_preview_proposed_steps(self):
        """Copia de revisión: no convierte una propuesta fallida en recorrido aprobado."""
        self._check_tour_editor()
        steps = [row._payload() for row in self.xas_tour_proposal_step_ids]
        self.env['web_tour.tour']._validate_help_steps(steps)
        draft = self.env['web_tour.tour'].new({
            'name': 'xas_guided_draft_review_%s_%s_%s' % (self.id, self.env.uid, self.xas_tour_reset_revision),
            'custom': True, 'url': '/tu_erp',
            'xas_help_title': self.xas_tour_proposal_title or self.name,
            'step_ids': [(0, 0, dict(step, sequence=index * 10)) for index, step in enumerate(steps, 1)],
        })
        return draft._open_help_sandbox(review_draft=True)

    def action_delete_tour(self):
        """Elimina únicamente el recorrido de esta pregunta, nunca su solución."""
        self._check_tour_editor()
        self.env.cr.execute('SELECT pg_try_advisory_xact_lock(hashtext(%s))', ('xas-tour-source:%s' % self.id,))
        if not self.env.cr.fetchone()[0]:
            raise UserError('El recorrido se está preparando. Espera a que termine antes de eliminarlo.')
        self.env.cr.execute('SELECT id FROM xas_ai_source WHERE id=%s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        tour = self.xas_tour_id
        if tour and self.search_count([('xas_tour_id', '=', tour.id), ('id', '!=', self.id)]):
            raise UserError('Este recorrido está compartido con otra pregunta. Sepáralo antes de eliminarlo.')
        if tour and not tour.xas_is_help_tour:
            raise UserError('Sólo se pueden eliminar desde aquí los recorridos de ayuda de TU ERP.')
        # No regenerar desde el cron ni aceptar resultados de trabajos anteriores.
        super(TourProposalStep, self.xas_tour_proposal_step_ids).unlink()
        values = {name: False for name in self._fields if name.startswith('xas_tour_')
                  and name not in {'xas_tour_proposal_step_ids', 'xas_tour_reset_revision'}}
        values.update(xas_tour_state='pending', xas_tour_generation=False,
                      xas_tour_reset_revision=self.xas_tour_reset_revision + 1,
                      xas_tour_retry_count=0, xas_tour_browser_attempts=0)
        super(KnowledgeTour, self).write(values)
        if tour:
            tour.unlink()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def write(self, vals):
        if 'xas_tour_reset_revision' in vals:
            raise AccessError('La revisión de eliminación sólo puede cambiarla el sistema.')
        result = super().write(vals)
        if {'name', 'xas_question', 'xas_content', 'xas_sources', 'xas_url', 'xas_documentation_version',
                'xas_documentation_attachment_ids'} & vals.keys():
            for step in self.xas_tour_proposal_step_ids:
                super(TourProposalStep, step).write({'xas_human_validated': False, 'xas_checked_by': False,
                    'xas_checked_at': False, 'xas_auto_state': 'pending', 'xas_auto_checked_at': False,
                    'xas_auto_message': 'Cambió la solución: revisa el paso otra vez.'})
        return result

    def _review_capture_payload(self, payload, controls):
        steps = []
        for step in payload.get('steps', []):
            if isinstance(step, dict):
                base = controls.get(step.get('control_id'), {}) if isinstance(step.get('control_id'), str) else {}
                steps.append(dict(step, **base) if base else dict(step,
                    trigger=step.get('trigger') or 'Control no reconocido: %s' % step.get('control_id')))
        self._review_sync_proposal(payload.get('title'), steps)

    def _generate_tour_proposal(self, agent, correction=None):
        title, steps = super()._generate_tour_proposal(agent, correction=correction)
        self._review_sync_proposal(title, steps)
        return title, steps

    def _proposal_edited(self):
        self._reset_tour_review()
        for source in self.filtered(lambda s: s.xas_tour_browser_state in ('queued', 'running', 'passed')):
            source._browser_write({'xas_tour_browser_state': 'obsolete'})

    def _review_sync_proposal(self, title, steps):
        """Conserva revisión y evidencia sólo si el paso no cambió de contenido/orden."""
        self.ensure_one()
        if not isinstance(steps, list) or not steps:
            return
        existing = list(self.xas_tour_proposal_step_ids)
        model = self.env['xas.ai.tour.proposal.step']
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            payload = {'trigger': str(step.get('trigger', 'Control pendiente de corregir'))[:300],
                'content': str(step.get('content') or 'Instrucción pendiente')[:1000],
                'run': step.get('run') if step.get('run') in ('click', 'edit') else 'click',
                'tooltip_position': step.get('tooltip_position') if step.get('tooltip_position') in ('top', 'bottom', 'left', 'right') else 'bottom',
                'xas_target_model': step.get('xas_target_model') or ''}
            if index < len(existing) and existing[index]._payload() == payload:
                continue
            values = {'xas_source_id': self.id, 'xas_sequence': (index + 1) * 10,
                'xas_trigger': payload['trigger'], 'xas_content': payload['content'], 'xas_run': payload['run'],
                'xas_position': payload['tooltip_position'], 'xas_model': payload['xas_target_model'],
                'xas_auto_state': 'pending', 'xas_auto_message': False, 'xas_auto_checked_at': False,
                'xas_human_validated': False, 'xas_checked_by': False, 'xas_checked_at': False}
            if index < len(existing):
                super(TourProposalStep, existing[index]).write(values)
            else:
                super(TourProposalStep, model).create(values)
        for step in existing[len(steps):]:
            super(TourProposalStep, step).unlink()
        super(ReviewedTourSource, self).write({'xas_tour_proposal_title': str(title or self.name)[:120]})

    def _review_browser_result(self, result):
        evidence = {item.get('step', index + 1): item for index, item in enumerate(result.get('evidence', [])) if isinstance(item, dict)}
        for index, step in enumerate(self.xas_tour_proposal_step_ids, 1):
            item = evidence.get(index, {})
            if not item and result.get('failed_step') != index and step.xas_auto_state == 'passed':
                continue  # Conserva la última evidencia de un paso que no cambió.
            state = 'passed' if item.get('visible') is True else 'failed' if result.get('failed_step') == index else 'pending'
            message = ('Control comprobado en la demo.' if state == 'passed' else
                result.get('error', 'Control no válido.') if state == 'failed' else 'Este paso todavía no se ha comprobado.')
            super(TourProposalStep, step).write({'xas_auto_state': state, 'xas_auto_message': message,
                'xas_auto_checked_at': (self.xas_tour_browser_finished or fields.Datetime.now()) if state != 'pending' else False})

    def _queue_tour_browser(self, title, steps):
        self._review_sync_proposal(title, steps)
        result = super()._queue_tour_browser(title, steps)
        super(KnowledgeTour, self).write({'xas_tour_wait_message': False, 'xas_tour_retry_at': False,
            'xas_tour_resume': False, 'xas_tour_retry_count': 0})
        return result

    def _browser_finish(self, result):
        valid_job = self.xas_tour_browser_state == 'running' and self.xas_tour_browser_snapshot == self._browser_snapshot()
        if valid_job:
            payload = json.loads(self.xas_tour_browser_payload)
            self._review_sync_proposal(payload['title'], payload['steps'])
        passed = super()._browser_finish(result)
        if valid_job:
            self._review_browser_result(result)
            if passed:
                super(KnowledgeTour, self).write({'xas_tour_wait_message': False, 'xas_tour_retry_at': False})
        return passed

    def _fail_tour_generation(self, reason, checkpoint=None):
        if checkpoint and checkpoint.get('steps') and not self.xas_tour_proposal_step_ids:
            self._review_sync_proposal(checkpoint.get('title'), checkpoint['steps'])
        result = super()._fail_tour_generation(reason, checkpoint)
        # Marca el primer prefijo inválido sin afirmar que los demás fueron comprobados.
        steps = [step._payload() for step in self.xas_tour_proposal_step_ids]
        if steps and not reason.startswith('La comprobación en la demo falló'):
            for index in range(len(steps)):
                try:
                    self._validate_tour_candidate(steps[:index + 1])
                except UserError as error:
                    self._review_browser_result({'failed_step': index + 1, 'error': str(error)})
                    break
        return result

    def action_check_reviewed_tour(self):
        self._check_tour_editor()
        steps = [step._payload() for step in self.xas_tour_proposal_step_ids]
        try:
            self._validate_tour_candidate(steps)
        except UserError as error:
            return self._fail_tour_generation(str(error), {'title': self.xas_tour_proposal_title, 'steps': steps})
        result = self._queue_tour_browser(self.xas_tour_proposal_title or self.name, steps)
        payload = json.loads(self.xas_tour_browser_payload)
        payload['human_review'] = True
        self._browser_write({'xas_tour_browser_payload': json.dumps(payload, ensure_ascii=False)})
        return result

    def action_approve_tour(self):
        self._check_tour_editor()
        rows = self.xas_tour_proposal_step_ids
        if not rows or any(not row.xas_human_validated for row in rows):
            raise UserError('Una persona debe validar cada paso de la propuesta antes de aprobar el recorrido.')
        native = [{'trigger': row.trigger, 'content': row.content, 'run': row.run,
            'tooltip_position': row.tooltip_position, 'xas_target_model': row.xas_target_model or ''} for row in self.xas_tour_id.step_ids]
        if native != [row._payload() for row in rows] or self.xas_tour_id.xas_help_title != self.xas_tour_proposal_title:
            raise UserError('La propuesta cambió. Comprueba el recorrido revisado en la demo antes de aprobarlo.')
        return super().action_approve_tour()
