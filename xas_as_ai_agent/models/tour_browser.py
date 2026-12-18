# Coder: Giovany Villarreal (giv@analytica.space)
"""Cola privada: el navegador se ejecuta fuera de los trabajadores HTTP."""
import hashlib
import json
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError
from odoo.modules.registry import Registry


PROTECTED = {'xas_tour_browser_state', 'xas_tour_browser_payload', 'xas_tour_browser_snapshot',
    'xas_tour_browser_report', 'xas_tour_browser_started', 'xas_tour_browser_finished',
    'xas_tour_browser_signature', 'xas_tour_browser_attempts'}


class BrowserKnowledge(models.Model):
    _inherit = 'xas.ai.source'

    xas_tour_browser_state = fields.Selection([
        ('queued', 'En espera del navegador'), ('running', 'Comprobando en demo'),
        ('passed', 'Validado en demo'), ('failed', 'No superó la comprobación'),
        ('obsolete', 'Cambió el contenido: vuelve a validar')], readonly=True, copy=False,
        string='Comprobación con navegador')
    xas_tour_browser_payload = fields.Text(readonly=True, copy=False, groups='base.group_system')
    xas_tour_browser_snapshot = fields.Char(readonly=True, copy=False)
    xas_tour_browser_signature = fields.Char(readonly=True, copy=False)
    xas_tour_browser_report = fields.Text(readonly=True, copy=False, string='Resultado de la comprobación')
    xas_tour_browser_started = fields.Datetime(readonly=True, copy=False, string='Inicio de comprobación')
    xas_tour_browser_finished = fields.Datetime(readonly=True, copy=False, string='Fin de comprobación')
    xas_tour_browser_attempts = fields.Integer(readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for key in PROTECTED:
                vals.pop(key, None)
        return super().create(vals_list)

    def write(self, vals):
        if PROTECTED & vals.keys():
            raise AccessError('La comprobación sólo puede actualizarla el servicio de navegador.')
        result = super().write(vals)
        for source in self.filtered('xas_tour_browser_state'):
            if source.xas_tour_browser_snapshot != source._browser_snapshot():
                source._browser_write({'xas_tour_browser_state': 'obsolete'})
        return result

    def _browser_write(self, vals):
        return super(BrowserKnowledge, self).write(vals)

    def _reset_tour_review(self):
        result = super()._reset_tour_review()
        for source in self.filtered(lambda s: s.xas_tour_browser_state == 'passed'):
            if source.xas_tour_browser_signature != source._tour_digest():
                source._browser_write({'xas_tour_browser_state': 'obsolete'})
        return result

    def _browser_snapshot(self):
        self.ensure_one()
        return hashlib.sha256(json.dumps([self._tour_digest(), self.name,
            self.xas_question, self.xas_sources, self.xas_url], ensure_ascii=False).encode()).hexdigest()

    def _queue_tour_browser(self, title, steps):
        self._check_tour_editor()
        self._browser_environment()  # Rechaza producción/configuración incorrecta antes de encolar.
        self.env.cr.execute('SELECT id FROM xas_ai_source WHERE id=%s FOR UPDATE', (self.id,))
        self.invalidate_recordset(['xas_tour_browser_state'])
        if self.xas_tour_browser_state in ('queued', 'running'):
            raise UserError('Este recorrido ya está esperando o ejecutando una comprobación.')
        self._browser_write({'xas_tour_browser_state': 'queued',
            'xas_tour_generation': 'checking',
            'xas_tour_browser_payload': json.dumps({'title': title, 'steps': steps}, ensure_ascii=False),
            'xas_tour_browser_snapshot': self._browser_snapshot(),
            'xas_tour_browser_signature': False, 'xas_tour_browser_started': False,
            'xas_tour_browser_finished': False, 'xas_tour_browser_attempts': 0,
            'xas_tour_browser_report': 'Pendiente de ejecutar los pasos en el navegador de la demo. '
                'El recorrido anterior se conserva hasta completar la comprobación.'})
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': 'Comprobación programada', 'message': 'El navegador comprobará los pasos en la demo. '
            'Actualiza este registro para consultar el resultado; no se publica automáticamente.',
            'type': 'info', 'sticky': False, 'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}

    def action_validate_tour_browser(self):
        self._check_tour_editor()
        if not self.xas_tour_id:
            raise UserError('Primero crea o importa un recorrido.')
        return self._queue_tour_browser(self.xas_tour_id.xas_help_title or self.name,
            [{'trigger': s.trigger, 'content': s.content, 'run': s.run,
              'tooltip_position': s.tooltip_position, 'xas_target_model': s.xas_target_model or ''}
             for s in self.xas_tour_id.step_ids])

    def _browser_environment(self):
        params = self.env['ir.config_parameter'].sudo()
        if self.env.cr.dbname != params.get_param('xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP'):
            raise UserError('La comprobación se solicita desde administración.')
        database = params.get_param('xas_as_ai_agent.tour_preview_database', '')
        host = urlsplit(params.get_param('xas_as_ai_agent.tour_preview_url', ''))
        if (not re.fullmatch(r'xas-tour-preview(?:-[a-z0-9-]+)?', database)
                or host.scheme != 'https' or host.hostname != database + '.analyticaspace.online'
                or host.username or host.password or host.port or host.query or host.fragment
                or host.path not in ('', '/')):
            raise UserError('Configura una URL HTTPS de la base aislada de recorridos.')
        return database, host.geturl().rstrip('/')

    def _browser_login(self):
        database, origin = self._browser_environment()
        with Registry(database).cursor() as cursor:
            sandbox = api.Environment(cursor, SUPERUSER_ID, {})
            if (sandbox['ir.config_parameter'].get_param('xas_as_ai_agent.is_tour_sandbox') != 'True'
                    or sandbox['ir.cron'].search_count([('active', '=', True)])):
                raise UserError('La demo debe estar aislada y sin tareas programadas activas.')
            user = sandbox['res.users'].search([('login', '=', 'xas-tour-reviewer'),
                ('active', '=', True), ('share', '=', False)], limit=1)
            if not user:
                raise UserError('No existe el revisor de pruebas.')
            token = secrets.token_urlsafe(32)
            expiry = fields.Datetime.now() + timedelta(minutes=5)
            access = sandbox['xas.tuerp.access.token'].create({
                'xas_token_hash': hashlib.sha256(token.encode()).hexdigest(),
                'xas_user_id': user.id, 'xas_expires_at': expiry,
                'xas_support_expires_at': expiry, 'xas_requested_by': 'tour-browser:%s' % self.id})
            cursor.commit()
        return {'origin': origin, 'login_url': origin + '/xas/access?' + urlencode({'token': token}),
                'token_id': access.id, 'database': database}

    def _browser_finish(self, result):
        """Método privado invocado sólo por el proceso del servidor, nunca por RPC."""
        self.ensure_one()
        if (self.xas_tour_browser_state != 'running'
                or self.xas_tour_browser_snapshot != self._browser_snapshot()):
            return False
        payload = json.loads(self.xas_tour_browser_payload)
        evidence = result.get('evidence', [])
        passed = (result.get('ok') is True and len(evidence) == len(payload['steps'])
                  and all(e.get('visible') is True for e in evidence))
        if passed:
            self._store_tour_draft(payload['title'], payload['steps'])
        report = {'environment': self._browser_environment()[0], 'engine': 'Chromium / Playwright',
            'read_only': True, 'attempts': self.xas_tour_browser_attempts, 'result': result}
        self._browser_write({'xas_tour_browser_state': 'passed' if passed else 'failed',
            'xas_tour_generation': 'done' if passed else 'failed',
            'xas_tour_browser_finished': fields.Datetime.now(),
            'xas_tour_browser_report': json.dumps(report, ensure_ascii=False, indent=2)[:24000],
            'xas_tour_browser_snapshot': self._browser_snapshot(),
            'xas_tour_browser_signature': self._tour_digest() if passed else False})
        if not passed:
            self._fail_tour_generation('La comprobación en la demo falló en el paso %s: %s %s' % (
                result.get('failed_step', 'sin determinar'), result.get('error', 'no se pudieron comprobar los controles.'),
                result.get('correction_error', '')))
        return passed

    def action_approve_tour(self):
        if self.xas_tour_browser_payload and (self.xas_tour_browser_state != 'passed'
                or self.xas_tour_browser_signature != self._tour_digest()):
            raise UserError('El recorrido necesita superar la comprobación con navegador en la demo. '
                            'Después compruébalo y apruébalo manualmente.')
        return super().action_approve_tour()
