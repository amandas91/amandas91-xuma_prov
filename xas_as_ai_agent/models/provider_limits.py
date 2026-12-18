# Coder: Giovany Villarreal (giv@analytica.space)
import hashlib
from datetime import timezone, timedelta
from html import escape
from zoneinfo import ZoneInfo

import requests
from odoo import api, fields, models, SUPERUSER_ID, Command
from odoo.exceptions import AccessError, UserError, ValidationError

from .agent import _TU_ERP_CONTEXT
from .ai_responses import ProviderError
from .provider_metrics import snapshot, nonnegative, consumed_percent
from .provider_payload import compact_evidence

CDMX = ZoneInfo('America/Mexico_City')


def key_scope(key):
    return hashlib.sha256((key or '').encode()).hexdigest()


class ProviderEvent(models.Model):
    _name = 'xas.ai.provider.event'
    _description = 'Lectura de cuota y consumo del proveedor IA'
    _order = 'id desc'
    _rec_name = 'xas_model'

    xas_model = fields.Char(string='Modelo utilizado', required=True, index=True, readonly=True)
    xas_primary = fields.Char(string='Modelo principal', readonly=True)
    xas_key_scope = fields.Char(index=True, readonly=True, groups='base.group_system')
    xas_status = fields.Integer(string='HTTP', readonly=True)
    xas_kind = fields.Selection([(key, label) for key, label in (
        ('success', 'Respuesta recibida'), ('quota', 'Cuota agotada'),
        ('organization', 'Límite de cuenta u organización'), ('credentials', 'Permisos o clave'),
        ('request', 'Solicitud incompatible'), ('size', 'Solicitud demasiado extensa'), ('response', 'Respuesta inválida'),
        ('connection', 'Conexión interrumpida'))], string='Resultado', readonly=True)
    xas_fallback = fields.Boolean(string='Se utilizó alternativa', readonly=True)
    xas_input_tokens = fields.Integer(string='Tokens de entrada', readonly=True)
    xas_output_tokens = fields.Integer(string='Tokens de salida', readonly=True)
    xas_usage_reported = fields.Boolean(string='Uso informado por Groq', readonly=True)
    xas_snapshot = fields.Json(readonly=True)
    xas_blocked_until = fields.Datetime(string='Reintentar después de', readonly=True, index=True)

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError('Las lecturas se registran exclusivamente al consultar el proveedor.')

    def write(self, vals):
        raise AccessError('El historial de consumo es de sólo lectura.')

    def unlink(self):
        raise AccessError('El historial de consumo es de sólo lectura.')

    @api.model
    def _record(self, vals):
        return super().create(vals)


class ProviderModel(models.Model):
    _inherit = 'xas.ai.provider.model'
    _order = 'xas_fallback_sequence, name'

    xas_fallback_sequence = fields.Integer(string='Orden', default=10)
    xas_chat_confirmed = fields.Boolean(string='Chat y JSON comprobados',
        help='Confirmación del administrador: este modelo permite conversación y salida JSON.')
    xas_fallback_allowed = fields.Boolean(string='Autorizar como alternativa',
        help='Autoriza enviarle consultas. Comprueba antes su compatibilidad y la cuota gratuita de tu cuenta.')

    @api.constrains('xas_fallback_sequence', 'xas_chat_confirmed', 'xas_fallback_allowed')
    def _check_fallback(self):
        for model in self:
            if model.xas_fallback_sequence < 1 or (model.xas_fallback_allowed and not model.xas_chat_confirmed):
                raise ValidationError('Indica un orden positivo y confirma chat/JSON antes de autorizar una alternativa.')


class LimitsAgent(models.AbstractModel):
    _inherit = 'xas.ai.agent'

    def _provider_latest(self, scope, model=None, organization=False):
        # Un cursor nuevo ve lecturas concurrentes aunque la consulta solicitante se revierta.
        with self.env.registry.cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            domain = [('xas_key_scope', '=', scope)]
            if model:
                domain += [('xas_model', '=', model), ('xas_status', '>', 0)]
            if organization:
                domain += [('xas_kind', '=', 'organization'),
                           ('xas_blocked_until', '>', fields.Datetime.now())]
            event = env['xas.ai.provider.event'].search(domain, limit=1)
            return {'blocked_until': event.xas_blocked_until,
                    'snapshot': event.xas_snapshot or {}} if event else {}

    def _provider_record(self, model, primary, scope, status, kind, data, metrics):
        usage = data.get('usage', {}) if isinstance(data, dict) else {}
        usage = usage if isinstance(usage, dict) else {}
        incoming, outgoing = nonnegative(usage.get('prompt_tokens')), nonnegative(usage.get('completion_tokens'))
        values = {'xas_model': model, 'xas_primary': primary, 'xas_key_scope': scope,
            'xas_status': status, 'xas_kind': kind, 'xas_fallback': model != primary,
            'xas_input_tokens': min(incoming or 0, 2147483647),
            'xas_output_tokens': min(outgoing or 0, 2147483647),
            'xas_usage_reported': incoming is not None and outgoing is not None,
            'xas_snapshot': metrics, 'xas_blocked_until': metrics.get('blocked_until') or False}
        # Sin claves foráneas a datos de la transacción en curso; nunca almacenar el cuerpo.
        with self.env.registry.cursor() as cursor:
            api.Environment(cursor, SUPERUSER_ID, {})['xas.ai.provider.event']._record(values)
            cursor.commit()

    def _complete_with_limits(self, prompt, question, max_tokens=1200, json_mode=False):
        params = self.env['ir.config_parameter'].sudo()
        if self.env.cr.dbname != params.get_param('xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP'):
            raise UserError('Las consultas de IA se realizan desde la base administradora.')
        key = params.get_param('xas_as_ai_agent.groq_api_key')
        if not key:
            raise UserError('Configura el proveedor de IA para investigar la propuesta.')
        scope = key_scope(key)
        primary = params.get_param('xas_as_ai_agent.model', 'openai/gpt-oss-20b')
        alternatives = []
        if params.get_param('xas_as_ai_agent.auto_fallback', 'False') == 'True':
            alternatives = self.env['xas.ai.provider.model'].sudo().search([
                ('active', '=', True), ('xas_chat_confirmed', '=', True),
                ('xas_fallback_allowed', '=', True), ('name', '!=', primary)], limit=2).mapped('name')
        global_limit = self._provider_latest(scope, organization=True)
        if global_limit:
            raise ProviderError('quota', 'Hay un límite vigente de cuenta u organización. Espera su reinicio; no se cambiará de modelo.',
                retry_at=global_limit['blocked_until'])
        context = params.get_param('xas_as_ai_agent.functional_context') or _TU_ERP_CONTEXT
        prompt = 'CONTEXTO FUNCIONAL:\n' + context[:6000] + '\n\nTAREA:\n' + prompt
        size_retried = False
        waits = []
        for model in dict.fromkeys([primary] + alternatives):
            previous = self._provider_latest(scope, model)
            if previous.get('blocked_until') and previous['blocked_until'] > fields.Datetime.now():
                waits.append(previous['blocked_until'])
                continue
            options = {'reasoning_effort': 'low'} if model.startswith('openai/gpt-oss') else {}
            if json_mode:
                options['response_format'] = {'type': 'json_object'}
            output_limit = max(1536, max_tokens) if options else max_tokens
            # Reserva respuesta y formato; bytes no equivalen a tokens, pero limitan
            # conservadoramente los extractos sin cortar instrucciones ni preguntas.
            token_limit = previous.get('snapshot', {}).get('tokens_limit') or 8000
            budget = max(1024, min(12000, token_limit - output_limit - 512))
            compacted = compact_evidence(prompt, question, budget)
            sent_prompt, sent_question = compacted or (prompt, question)
            for size_attempt in range(2):
                try:
                    response = requests.post('https://api.groq.com/openai/v1/chat/completions',
                        headers={'Authorization': 'Bearer ' + key}, timeout=(5, 25), json={
                            'model': model, 'messages': [{'role': 'system', 'content': sent_prompt},
                            {'role': 'user', 'content': sent_question}], 'temperature': .2,
                            'max_tokens': output_limit, **options})
                except requests.RequestException:
                    self._provider_record(model, primary, scope, 0, 'connection', {}, {})
                    raise ProviderError('connection', 'El proveedor de IA no está disponible o tardó demasiado. Intenta más tarde.') from None
                try:
                    data = response.json()
                except (ValueError, TypeError):
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                status = response.status_code
                metrics = snapshot(response.headers, fields.Datetime.now(), status, data.get('error'))
                kind = ('success' if status == 200 else 'organization' if metrics['organization_blocked']
                        else 'size' if status == 413 else 'quota' if status == 429
                        else 'credentials' if status in (401, 403)
                        else 'request' if status == 400 else 'connection')
                if kind != 'size':
                    break
                self._provider_record(model, primary, scope, status, kind, data, metrics)
                current_size = len(sent_prompt.encode('utf-8')) + len(sent_question.encode('utf-8'))
                reduced = compact_evidence(sent_prompt, sent_question, current_size * 2 // 3)
                if size_attempt or size_retried or not reduced:
                    raise ProviderError('size', 'La información necesaria para esta consulta supera el tamaño admitido por la IA. '
                        'Intenta una pregunta más específica o solicita ayuda a un consultor.')
                sent_prompt, sent_question = reduced
                size_retried = True
            answer = None
            if status == 200:
                try:
                    answer = data['choices'][0]['message']['content']
                except (KeyError, IndexError, TypeError):
                    pass
                if not isinstance(answer, str) or not answer.strip():
                    kind = 'response'
            self._provider_record(model, primary, scope, status, kind, data, metrics)
            if kind == 'success':
                return answer.strip()
            if kind == 'organization':
                raise ProviderError('quota', 'Groq informó un límite de cuenta u organización; no se probarán otras alternativas.',
                    retry_at=fields.Datetime.to_datetime(metrics.get('blocked_until')))
            if status == 429:
                waits.append(fields.Datetime.to_datetime(metrics.get('blocked_until')) or fields.Datetime.now() + timedelta(seconds=60))
                continue
            if kind == 'credentials':
                raise ProviderError('credentials', 'El proveedor rechazó la clave o los permisos. Revisa la configuración.')
            if kind == 'request':
                raise ProviderError('request', 'El proveedor rechazó los parámetros o el modelo. Revisa su compatibilidad.')
            if kind == 'response':
                raise ProviderError('response', 'El proveedor devolvió una respuesta vacía o incompleta. Puedes reintentar.')
            raise ProviderError('connection', 'El proveedor de IA no está disponible. Intenta más tarde.')
        retry_at = min(waits) if waits else fields.Datetime.now() + timedelta(seconds=60)
        label = 'El modelo principal y las alternativas autorizadas' if alternatives else 'El modelo principal'
        verb = 'no tienen' if alternatives else 'no tiene'
        local = retry_at.replace(tzinfo=timezone.utc).astimezone(CDMX).strftime('%d/%m %H:%M:%S')
        raise ProviderError('quota', '%s %s cuota suficiente para esta solicitud. '
            'Reintento permitido a partir del %s CDMX, según el proveedor.' % (label, verb, local), retry_at=retry_at)


class LimitsSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    xas_ai_auto_fallback = fields.Boolean(string='Cambio automático al agotarse la cuota',
        config_parameter='xas_as_ai_agent.auto_fallback', groups='base.group_system')
    xas_ai_fallback_catalog_ids = fields.Many2many('xas.ai.provider.model',
        string='Alternativas autorizadas y su orden', groups='base.group_system')
    xas_ai_provider_dashboard = fields.Html(string='Consumo y disponibilidad',
        compute='_compute_provider_dashboard', sanitize=True, groups='base.group_system')

    def get_values(self):
        values = super().get_values()
        if self.env.user.has_group('base.group_system'):
            values['xas_ai_fallback_catalog_ids'] = [Command.set(
                self.env['xas.ai.provider.model'].search([]).ids)]
        return values

    def _check_provider_admin(self):
        self.ensure_one()
        if (not self.env.user.has_group('base.group_system') or self.env.cr.dbname !=
                self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP')):
            raise AccessError('Consulta y configura los indicadores en la base administradora.')

    def action_refresh_provider_metrics(self):
        self._check_provider_admin()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_probe_provider_limits(self):
        self._check_provider_admin()
        try:
            self.env['xas.ai.agent']._complete('Responde únicamente OK.', 'Prueba técnica de disponibilidad.', max_tokens=16)
            message, level = 'Lectura actualizada. Se registró el uso real de esta prueba.', 'success'
        except (ProviderError, UserError) as error:
            message, level = str(error), 'warning'
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': 'Disponibilidad de Groq', 'message': message, 'type': level,
            'sticky': False, 'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}

    def action_open_provider_events(self):
        self._check_provider_admin()
        scope = key_scope(self.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.groq_api_key', ''))
        return {'type': 'ir.actions.act_window', 'name': 'Historial técnico del proveedor IA',
            'res_model': 'xas.ai.provider.event', 'view_mode': 'list',
            'domain': [('xas_key_scope', '=', scope)], 'target': 'current'}

    @api.depends('xas_ai_model', 'xas_ai_model_id')
    def _compute_provider_dashboard(self):
        for record in self:
            record.xas_ai_provider_dashboard = record._provider_dashboard_html()

    def _provider_dashboard_html(self):
        params = self.env['ir.config_parameter'].sudo()
        if self.env.cr.dbname != params.get_param('xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP'):
            return '<p>Los indicadores se consultan en la base administradora.</p>'
        primary = params.get_param('xas_as_ai_agent.model', 'openai/gpt-oss-20b')
        key = params.get_param('xas_as_ai_agent.groq_api_key', '')
        scope = key_scope(key)
        now = fields.Datetime.now()
        midnight = now.replace(tzinfo=timezone.utc).astimezone(CDMX).replace(hour=0, minute=0, second=0, microsecond=0)
        midnight = midnight.astimezone(timezone.utc).replace(tzinfo=None)

        def number(value):
            return f'{value:,}' if value is not None else 'No informado'

        def clock(value):
            if not value:
                return 'No informado'
            date = fields.Datetime.to_datetime(value)
            return date.replace(tzinfo=timezone.utc).astimezone(CDMX).strftime('%d/%m %H:%M:%S') + ' CDMX'

        def gauge(title, ceiling, balance):
            percentage = consumed_percent(ceiling, balance)
            label = f'{percentage:g}%' if percentage is not None else 'Sin lectura'
            angle = (percentage or 0) * 1.8 - 90
            needle = ('<span class="xas_gauge_needle" style="transform:rotate(%sdeg)"></span>' % angle
                if percentage is not None else '')
            return ('<div class="xas_quota_gauge"><h5>%s</h5>'
                '<div class="xas_gauge_dial" role="img" aria-label="%s: %s consumido">'
                '<div class="xas_gauge_arc"></div>%s<span class="xas_gauge_hub"></span></div>'
                '<div class="xas_gauge_scale"><span>0%%</span><span>50%%</span><span>100%%</span></div>'
                '<strong class="xas_gauge_value">%s</strong><span class="xas_gauge_caption">%s</span>'
                '<p><b>%s</b> disponibles de <b>%s</b></p></div>') % (
                    escape(title), escape(title), label, needle, label,
                    'consumido' if percentage is not None else 'Cuota no informada por el proveedor',
                    number(balance), number(ceiling))

        with self.env.registry.cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            events = env['xas.ai.provider.event']
            domain = [('xas_key_scope', '=', scope)]
            first = events.search(domain, order='id', limit=1)
            last_success = events.search(domain + [('xas_kind', '=', 'success')], limit=1)
            cursor.execute('SELECT count(*), count(*) FILTER (WHERE xas_kind=\'success\'), '
                'COALESCE(sum(xas_input_tokens),0), COALESCE(sum(xas_output_tokens),0), '
                'count(*) FILTER (WHERE NOT xas_usage_reported) FROM xas_ai_provider_event '
                'WHERE xas_key_scope=%s AND create_date >= %s', (scope, midnight))
            attempts, successes, incoming, outgoing, unknown = cursor.fetchone()
            last_model = last_success.xas_model or 'Todavía sin respuestas registradas'
            parts = ['<div class="xas_provider_dashboard"><div class="xas_provider_summary">',
                '<div><small>Modelo principal</small><strong>%s</strong></div>' % escape(primary),
                '<div><small>Último modelo que respondió</small><strong>%s</strong></div>' % escape(last_model),
                '</div><div class="xas_provider_summary">',
                '<div><small>Solicitudes de TU ERP hoy · CDMX</small><strong>%s intento%s · %s respuesta%s</strong></div>' %
                (attempts, '' if attempts == 1 else 's', successes, '' if successes == 1 else 's'),
                '<div><small>Tokens informados hoy por Groq</small><strong>%s entrada · %s salida</strong></div>' % (number(incoming), number(outgoing)),
                '</div><p class="text-muted">Registro iniciado: %s. Sólo incluye llamadas de TU ERP desde esta actualización; '
                'no reconstruye el historial anterior ni mide gasto monetario. %s intento%s de hoy sin uso de tokens informado.</p>' %
                (escape(clock(first.create_date)) if first else 'aún sin lecturas', unknown, '' if unknown == 1 else 's')]
            names = list(dict.fromkeys([primary] + self.env['xas.ai.provider.model'].search([
                ('xas_fallback_allowed', '=', True)]).mapped('name')))
            for name in names:
                latest = events.search(domain + [('xas_model', '=', name), ('xas_status', '>', 0)], limit=1)
                metrics = latest.xas_snapshot or {}
                limit, remaining = metrics.get('requests_limit'), metrics.get('requests_remaining')
                used = max(0, limit - remaining) if limit is not None and remaining is not None else None
                blocked = latest.xas_blocked_until and latest.xas_blocked_until > now
                parts += ['<section class="xas_provider_model"><h4>%s</h4>' % escape(name),
                    '<p>%s · Última lectura: %s</p>' % (
                        'En espera por cuota' if blocked else 'Sin lecturas' if not latest else 'Disponibilidad según la última lectura',
                        escape(clock(latest.create_date)) if latest else 'sin consultar'),
                    '<div class="xas_provider_summary"><div><small>Solicitudes por día · organización</small>'
                    '<strong>Consumidas: %s · Límite: %s · Disponibles: %s</strong></div>' % (number(used), number(limit), number(remaining)),
                    '<div><small>Tokens por minuto · organización</small><strong>%s restantes / %s límite</strong></div></div>' %
                    (number(metrics.get('tokens_remaining')), number(metrics.get('tokens_limit')))]
                parts.append('<div class="xas_quota_cluster">%s%s</div>' % (
                    gauge('Solicitudes por día', limit, remaining),
                    gauge('Tokens por minuto', metrics.get('tokens_limit'), metrics.get('tokens_remaining'))))
                parts.append('<p class="text-muted mt-2">Reinicio de solicitudes: %s · Reinicio de tokens: %s</p>' % (
                    escape(clock(metrics.get('requests_reset'))), escape(clock(metrics.get('tokens_reset')))))
                if metrics.get('tokens_reset') and fields.Datetime.to_datetime(metrics['tokens_reset']) <= now:
                    parts.append('<p class="text-warning">La ventana de tokens de esta lectura ya terminó; actualiza para conocer el saldo actual.</p>')
                if latest and latest.xas_fallback:
                    parts.append('<p class="text-info">Se intentó esta alternativa por falta de cuota del principal; no se cambió el modelo guardado.</p>')
                parts.append('</section>')
            parts.append('<p class="text-muted">Los saldos son fotografías de Groq, no datos en tiempo real. '
                'Otros usos de la misma organización pueden cambiarlos. Tokens diarios y límites no informados no se estiman.</p></div>')
            return ''.join(parts)
