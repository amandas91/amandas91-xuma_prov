# -*- coding: utf-8 -*-

from datetime import timedelta
import logging

from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import AccessError, ValidationError
from odoo.modules.registry import Registry
from odoo.tools import html2plaintext
from markupsafe import Markup, escape


_logger = logging.getLogger(__name__)


class TuErpSupportRequest(models.Model):
    _name = 'xas.tuerp.support.request'
    _description = 'Solicitud y sesión de soporte TU ERP'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'xas_priority desc, xas_requested_at asc, id asc'
    _rec_name = 'xas_subject'

    xas_instance_id = fields.Many2one(
        'xas.tuerp.customer.instance', string='Instancia',
        ondelete='set null', index=True, tracking=True,
        help='La referencia queda vacía si la instancia se elimina; el soporte se conserva en el historial.',
    )
    xas_deletion_history_ids = fields.Many2many(
        'xas.tuerp.database.deletion.history',
        'xas_tuerp_deletion_history_support_rel',
        'xas_support_request_id', 'xas_history_id',
        string='Historiales de eliminación', readonly=True, copy=False,
    )
    xas_subject = fields.Char(string='Asunto', required=True, tracking=True)
    xas_is_assigned_technician = fields.Boolean(compute='_compute_assigned_technician', string='Técnico responsable actual')

    @api.depends('xas_support_user_id')
    @api.depends_context('uid')
    def _compute_assigned_technician(self):
        for ticket in self:
            ticket.xas_is_assigned_technician = ticket.xas_support_user_id == self.env.user

    xas_channel_notice_id = fields.Many2one('mail.message', string='Aviso en el canal', readonly=True, copy=False, ondelete='set null')

    xas_initial_message_id = fields.Many2one('mail.message', string='Mensaje inicial', readonly=True, copy=False, ondelete='set null')

    xas_description = fields.Text(string='Descripción del problema', required=True, tracking=True)
    xas_requested_by_name = fields.Char(string='Solicitado por', required=True, tracking=True)
    xas_requested_by_login = fields.Char(string='Usuario solicitante', tracking=True)
    xas_requester_partner_id = fields.Many2one(
        'res.partner', string='Contacto solicitante', readonly=True, index=True,
        help='Contacto que recibe las notificaciones del ticket como seguidor.',
    )
    xas_support_user_id = fields.Many2one(
        'res.users', string='Técnico asignado', index=True, tracking=True,
    )
    # Coder: Giovany Villarreal (giv@analytica.space)
    xas_support_kind = fields.Selection([('conversation', 'Atención por mensajes'),
        ('access', 'Acceso técnico')], default='access', required=True, tracking=True)
    xas_customer_archived = fields.Boolean(
        string='Oculta de la lista del solicitante', default=False, copy=False,
        help='Preferencia personal del solicitante; no archiva ni cierra el ticket en administración.',
    )
    xas_customer_read_message_id = fields.Integer(string='Último mensaje leído por el cliente', default=0, copy=False)
    xas_technician_typing_until = fields.Datetime(string='Escritura del técnico hasta', copy=False)
    xas_plan = fields.Char(string='Plan al solicitar', readonly=True)
    xas_priority = fields.Integer(string='Prioridad', readonly=True, index=True)
    xas_state = fields.Selection([
        ('open', 'Pendiente de atención'),
        ('waiting_access', 'Esperando autorización'),
        ('authorized', 'Autorizado'),
        ('in_progress', 'En proceso'),
        ('done', 'Finalizado'),
        ('cancelled', 'Cancelado'),
        ('expired', 'Acceso vencido'),
    ], string='Estado', default='authorized', required=True, index=True, tracking=True)
    xas_requested_at = fields.Datetime(
        string='Fecha de solicitud', default=fields.Datetime.now, required=True, readonly=True,
    )
    xas_connected_at = fields.Datetime(string='Hora de conexión', readonly=True, tracking=True)
    xas_access_expires_at = fields.Datetime(
        string='Acceso disponible hasta', readonly=True, index=True, tracking=True,
    )
    xas_access_duration_minutes = fields.Integer(
        string='Duración autorizada (minutos)', readonly=True,
    )
    xas_countdown_deadline = fields.Datetime(
        string='Vencimiento del soporte', compute='_compute_countdown',
    )
    xas_countdown_server_now = fields.Datetime(
        string='Hora del servidor', compute='_compute_countdown',
    )
    xas_closed_at = fields.Datetime(string='Hora de cierre', readonly=True, tracking=True)
    xas_target_login = fields.Char(string='Usuario atendido', readonly=True, tracking=True)
    xas_work_summary = fields.Text(string='Trabajo realizado', tracking=True)
    xas_resolution = fields.Text(string='Resolución / resultado', tracking=True)
    xas_can_open_instance = fields.Boolean(
        string='Puede abrir la instancia', compute='_compute_can_open_instance',
    )

    @api.depends(
        'xas_state', 'xas_requested_at', 'xas_connected_at',
        'xas_access_expires_at', 'xas_access_duration_minutes',
    )
    def _compute_countdown(self):
        """Envía al cliente el límite y una referencia del reloj del servidor."""
        now = fields.Datetime.now()
        for support_request in self:
            support_request.xas_countdown_server_now = now
            support_request.xas_countdown_deadline = (
                support_request._effective_access_expiry()
                if support_request.xas_state == 'in_progress'
                and support_request.xas_connected_at else False
            )

    @api.depends('xas_state', 'xas_access_expires_at', 'xas_requested_at', 'xas_connected_at')
    def _compute_can_open_instance(self):
        """Oculta el acceso en cuanto termina el periodo autorizado."""
        now = fields.Datetime.now()
        for support_request in self:
            support_request.xas_can_open_instance = (
                bool(support_request.xas_instance_id)
                and
                support_request.xas_state in ('authorized', 'in_progress')
                and support_request._effective_access_expiry() > now
            )

    @api.constrains('xas_support_user_id')
    def _check_support_user(self):
        for request in self:
            if request.xas_support_user_id and not request.xas_support_user_id.has_group(
                'xas_tu_erp_administrator.group_xas_tuerp_support'
            ):
                raise ValidationError('El usuario seleccionado no está designado como técnico de soporte.')

    @api.constrains('xas_support_kind', 'xas_state', 'xas_support_user_id')
    def _check_support_mode(self):
        for ticket in self:
            if ticket.xas_support_kind == 'conversation' and ticket.xas_state not in ('open', 'waiting_access', 'done', 'cancelled'):
                raise ValidationError('La atención por mensajes no implica autorización de acceso.')
            if ticket.xas_support_kind == 'access' and not ticket.xas_support_user_id:
                raise ValidationError('El acceso técnico requiere un técnico asignado.')

    def message_post(self, **kwargs):
        if self.env.uid != SUPERUSER_ID:
            if kwargs.get('author_id') and kwargs['author_id'] != self.env.user.partner_id.id:
                raise AccessError('Publica los mensajes con tu propia identidad.')
            for ticket in self:
                if not self.env.user.has_group('base.group_system'):
                    ticket._check_assigned_technician()
        message = super().message_post(**kwargs)
        if message.subtype_id == self.env.ref('mail.mt_comment'):
            if message.author_id != self.xas_requester_partner_id:
                self.with_user(SUPERUSER_ID).write({'xas_technician_typing_until': False})
            self._notify_conversation()
        return message

    def _notify_conversation(self):
        # Coder: Giovany Villarreal (giv@analytica.space)
        # El contenido se consulta con permisos; el bus sólo anuncia cambios.
        if self.env.context.get('xas_support_migration'):
            return
        for ticket in self:
            recipients = ticket.xas_support_user_id | self.env.ref('base.group_system').user_ids
            for user in recipients:
                self.env['bus.bus']._sendone(user.partner_id, 'xas_support_updated', {'id': ticket.id})
            database = ticket.xas_instance_id.xas_database_name
            login = ticket.xas_requested_by_login
            ticket_id = ticket.id
            if not database or not login:
                continue
            def notify_customer(database=database, login=login, ticket_id=ticket_id):
                try:
                    with Registry(database).cursor() as cursor:
                        target = api.Environment(cursor, SUPERUSER_ID, {})
                        user = target['res.users'].search([('login', '=', login)], limit=1)
                        if user:
                            target['bus.bus']._sendone(user.partner_id, 'xas_support_updated', {'id': ticket_id})
                            cursor.commit()
                except Exception:
                    _logger.exception('No se pudo notificar el cambio de conversación.')
            self.env.cr.postcommit.add(notify_customer)

    def get_conversation(self):
        self.ensure_one()
        self.check_access('read')
        return self._serialize_customer(False)

    def _check_assigned_technician(self):
        self.ensure_one()
        if self.env.user != self.xas_support_user_id:
            raise AccessError('Esta solicitud de soporte fue autorizada para otro técnico.')

    def write(self, values):
        if self.env.uid != SUPERUSER_ID:
            if 'xas_support_user_id' in values and not self.env.user.has_group('base.group_system'):
                raise AccessError('Sólo el administrador puede reasignar un ticket.')
            if set(values) & {'xas_support_kind', 'xas_priority', 'xas_plan', 'xas_instance_id',
                              'xas_requested_by_login', 'xas_requester_partner_id', 'xas_requested_at', 'xas_customer_archived',
                              'xas_customer_read_message_id', 'xas_technician_typing_until', 'xas_initial_message_id', 'xas_channel_notice_id'}:
                raise AccessError('La identidad, prioridad y autorización las actualiza el servicio.')
            for ticket in self:
                if ticket.xas_support_kind == 'conversation' and values.get('xas_state') in ('authorized', 'in_progress'):
                    raise AccessError('El cliente debe autorizar expresamente el acceso.')
                if not self.env.user.has_group('base.group_system') and ticket.xas_support_user_id != self.env.user:
                    raise AccessError('Primero toma el ticket para atenderlo.')
        previous_technicians = {ticket.id: ticket.xas_support_user_id.partner_id for ticket in self} if 'xas_support_user_id' in values else {}
        result = super().write(values)
        if 'xas_support_user_id' in values:
            for ticket in self:
                previous = previous_technicians[ticket.id]
                current = ticket.xas_support_user_id.partner_id
                if previous and previous != current and previous != ticket.xas_requester_partner_id:
                    ticket.message_unsubscribe(partner_ids=previous.ids)
                if current:
                    ticket.message_subscribe(partner_ids=current.ids)
        if set(values) & {'xas_state', 'xas_support_user_id'}:
            self._notify_conversation()
            self._refresh_channel_notice()
        return result

    def action_take_ticket(self):
        self.ensure_one()
        if not self.env.user.has_group('xas_tu_erp_administrator.group_xas_tuerp_support'):
            raise AccessError('Sólo un técnico de soporte puede tomar el ticket.')
        self.env.cr.execute('SELECT id FROM xas_tuerp_support_request WHERE id = %s FOR UPDATE', (self.id,))
        self.invalidate_recordset(['xas_support_user_id', 'xas_state'])
        if self.xas_support_user_id or self.xas_state != 'open':
            raise ValidationError('El ticket ya está asignado o no está abierto.')
        self.with_user(SUPERUSER_ID).write({'xas_support_user_id': self.env.user.id})
        self.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        return True

    def _customer_messages(self):
        return self.message_ids.filtered(lambda message:
            message.subtype_id == self.env.ref('mail.mt_comment')
            and message.message_type in ('comment', 'email')).sorted(lambda message: (message.date, message.id))

    def action_request_customer_access(self):
        self.ensure_one()
        self._check_assigned_technician()
        if self.xas_support_kind != 'conversation' or self.xas_state != 'open':
            raise ValidationError('Solicita acceso desde un ticket de atención por mensajes abierto.')
        if not self._customer_messages().filtered(lambda message: message.author_id != self.xas_requester_partner_id):
            raise ValidationError('Primero orienta al cliente mediante Enviar mensaje en el chatter.')
        self.write({'xas_state': 'waiting_access'})
        return True

    def _customer_notification_status(self):
        # Coder: Giovany Villarreal (giv@analytica.space)
        self.ensure_one()
        unread = self._customer_messages().filtered(lambda message:
            message.author_id != self.xas_requester_partner_id
            and message.id > self.xas_customer_read_message_id)
        remaining = max(0, int((self.xas_technician_typing_until - fields.Datetime.now()).total_seconds() * 1000)) if self.xas_technician_typing_until and self.xas_state not in ('done', 'cancelled', 'expired') else 0
        return {'id': self.id, 'unread_count': len(unread),
                'last_unread_id': max(unread.ids, default=0),
                'read_through_id': self.xas_customer_read_message_id, 'typing_remaining_ms': remaining}

    def set_customer_typing(self, typing):
        """El redactor nativo comunica actividad, nunca el contenido del borrador."""
        self.ensure_one()
        self.check_access('write')
        if not isinstance(typing, bool):
            raise ValidationError('Indica un estado de escritura válido.')
        if not self.env.user.has_group('base.group_system'):
            self._check_assigned_technician()
        active = typing and self.xas_state not in ('done', 'cancelled', 'expired')
        self.with_user(SUPERUSER_ID).write({'xas_technician_typing_until':
            fields.Datetime.now() + timedelta(seconds=8) if active else False})
        self._notify_conversation()
        return True

    def _serialize_customer(self, paid):
        self.ensure_one()
        return {**self._customer_notification_status(), 'id': self.id, 'subject': self.xas_subject, 'description': self.xas_description,
            'state': 'done' if self.xas_state in ('done', 'cancelled', 'expired') else 'open',
            'consultant': self.xas_support_user_id.name or '',
            'archived': self.xas_customer_archived,
            'access_authorized': self.xas_support_kind == 'access',
            'updated_at': fields.Datetime.to_string(self._customer_messages()[-1].date if self._customer_messages() else self.xas_requested_at),
            'can_authorize': bool(paid and self.xas_support_kind == 'conversation'
                and self.xas_state == 'waiting_access' and self.xas_support_user_id),
            'messages': [{'id': message.id,
                'initial': message == self.xas_initial_message_id,
                'from_customer': message.author_id == self.xas_requester_partner_id, 'author': message.author_id.name or 'Consultor',
                'body': html2plaintext(message.body or ''), 'date': fields.Datetime.to_string(message.date)}
                for message in self._customer_messages()]}

    @api.model
    def _agent_dispatch(self, account, login, name, operation, values, paid):
        if self.env.uid != SUPERUSER_ID:
            raise AccessError('Servicio reservado al servidor.')
        agent = self.env['xas.ai.agent']
        domain = [('xas_instance_id', '=', account.id), ('xas_requested_by_login', '=', login)]
        if operation == 'create':
            partner = self.search(domain, limit=1).xas_requester_partner_id
            if not partner:
                partner = self.env['res.partner'].create({'name': name or login,
                    'email': login if '@' in login else False})
            ticket = self.create({'xas_instance_id': account.id,
                'xas_subject': agent._text(values.get('subject'), 120),
                'xas_description': agent._text(values.get('description'), 4000),
                'xas_requested_by_name': name or login, 'xas_requested_by_login': login,
                'xas_requester_partner_id': partner.id, 'xas_support_kind': 'conversation',
                'xas_state': 'open', 'xas_plan': account.xas_plan_id.name or 'Gratuito',
                'xas_priority': max(1, account.xas_plan_id.xas_level) if paid else 0})
            ticket.message_subscribe(partner_ids=[partner.id])
            return {'id': ticket.id}
        if operation == 'notifications':
            return [ticket._customer_notification_status() for ticket in self.search(domain)]
        if operation == 'list':
            return [ticket._serialize_customer(paid) for ticket in self.search(domain, order='id desc')]
        ticket = self.search(domain + [('id', '=', values.get('ticket_id'))], limit=1)
        if not ticket:
            raise AccessError('No puedes consultar este ticket.')
        if operation == 'read':
            message_id = values.get('message_id')
            if type(message_id) is not int or message_id <= 0:
                raise ValidationError('Indica el mensaje leído.')
            if message_id not in ticket._customer_messages().filtered(lambda message:
                    message.author_id != ticket.xas_requester_partner_id).ids:
                raise AccessError('El mensaje no pertenece a esta conversación.')
            # El límite enviado es lo que se mostró, no los mensajes que lleguen después.
            self.env.cr.execute('SELECT id FROM xas_tuerp_support_request WHERE id = %s FOR UPDATE', (ticket.id,))
            ticket.invalidate_recordset(['xas_customer_read_message_id'])
            if message_id > ticket.xas_customer_read_message_id:
                ticket.write({'xas_customer_read_message_id': message_id})
                ticket._notify_conversation()
            return ticket._customer_notification_status()
        if operation == 'archive':
            # La búsqueda anterior vincula el ticket a la base y al usuario autenticado.
            archived = values.get('archived')
            if not isinstance(archived, bool):
                raise ValidationError('Indica si deseas archivar o desarchivar la conversación.')
            ticket.write({'xas_customer_archived': archived})
            ticket._notify_conversation()
            return ticket._serialize_customer(paid)
        if operation == 'message':
            if ticket.xas_state in ('done', 'cancelled', 'expired'):
                raise ValidationError('Este ticket está cerrado. Crea una nueva solicitud.')
            if not ticket.xas_requester_partner_id:
                partner = self.env['res.partner'].create({'name': name or login,
                    'email': login if '@' in login else False})
                ticket.xas_requester_partner_id = partner
                ticket.message_subscribe(partner_ids=[partner.id])
            body = agent._text(values.get('body'), 4000)
            ticket.message_post(body=Markup('<p>%s</p>') % escape(body).replace('\n', Markup('<br/>')),
                author_id=ticket.xas_requester_partner_id.id, message_type='comment',
                subtype_xmlid='mail.mt_comment', email_from=ticket.xas_requester_partner_id.email or False)
            return ticket._serialize_customer(paid)
        if operation == 'authorize':
            self.env.cr.execute('SELECT id FROM xas_tuerp_support_request WHERE id = %s FOR UPDATE', (ticket.id,))
            ticket.invalidate_recordset()
            if not paid:
                raise ValidationError('Tu plan no incluye acceso técnico a la base.')
            if values.get('consent') is not True:
                raise ValidationError('Debes autorizar expresamente el acceso temporal.')
            if not ticket._serialize_customer(paid)['can_authorize']:
                raise ValidationError('No hay una solicitud de acceso pendiente para este ticket.')
            ticket.write({'xas_support_kind': 'access', 'xas_state': 'authorized',
                'xas_requested_at': fields.Datetime.now(),
                'xas_access_duration_minutes': self._configured_access_minutes()})
            ticket.message_post(body='El cliente autorizó expresamente el acceso temporal a su base.',
                author_id=ticket.xas_requester_partner_id.id, subtype_xmlid='mail.mt_note')
            return {'id': ticket.id, 'state': ticket.xas_state}
        raise ValidationError('Operación desconocida.')

    @api.model
    def _migrate_legacy_ai_tickets(self):
        """Conserva el historial anterior una sola vez en el soporte nativo."""
        if self.env.uid != SUPERUSER_ID:
            raise AccessError('Migración reservada al servicio.')
        if 'xas.ai.ticket' not in self.env:
            return 0
        data = self.env['ir.model.data']
        migrated = 0
        for old in self.env['xas.ai.ticket'].search([]):
            key = 'legacy_support_%s' % old.id
            if data.search_count([('module', '=', 'xas_as_ai_agent'), ('name', '=', key)]):
                continue
            account = self.env['xas.tuerp.customer.instance'].search([
                ('xas_database_name', '=', old.xas_database)], limit=1)
            if not account:
                raise ValidationError('No se encontró la instancia del ticket anterior %s.' % old.id)
            ticket = self.browse(old.xas_access_request_id).exists() if old.xas_access_request_id else self.browse()
            if ticket and ticket.xas_instance_id != account:
                raise ValidationError('La autorización anterior no corresponde al ticket %s.' % old.id)
            partner = ticket.xas_requester_partner_id
            if not partner:
                partner = self.env['res.partner'].create({'name': old.xas_requester_name or old.xas_requester,
                    'email': old.xas_requester if '@' in old.xas_requester else False})
            if not ticket:
                technician = old.xas_consultant_id
                if technician and not technician.has_group('xas_tu_erp_administrator.group_xas_tuerp_support'):
                    technician = self.env['res.users']
                ticket = self.create({'xas_instance_id': account.id, 'xas_subject': old.name,
                    'xas_description': old.xas_description, 'xas_requested_by_login': old.xas_requester,
                    'xas_requested_by_name': old.xas_requester_name or old.xas_requester,
                    'xas_support_user_id': technician.id, 'xas_support_kind': 'conversation',
                    'xas_state': 'done' if old.xas_state == 'done' else 'open',
                    'xas_requested_at': old.create_date, 'xas_requester_partner_id': partner.id})
            ticket.write({'xas_plan': old.xas_plan, 'xas_priority': old.xas_priority,
                'xas_requester_partner_id': partner.id})
            ticket.message_subscribe(partner_ids=[partner.id])
            wrappers = set()
            for message in old.xas_message_ids:
                wrappers.add(str(Markup('<p><strong>%s</strong>: %s</p>') % (
                    escape(message.xas_author), escape(message.xas_body))))
                author = partner if message.xas_from_customer else old.xas_consultant_id.partner_id
                if not message.xas_from_customer and (not author or author.name != message.xas_author):
                    author = self.env['res.partner'].create({'name': message.xas_author})
                self.env['mail.message'].create({'model': self._name, 'res_id': ticket.id,
                    'body': Markup('<p>%s</p>') % escape(message.xas_body).replace('\n', Markup('<br/>')),
                    'author_id': author.id, 'email_from': author.email or False,
                    'message_type': 'comment', 'subtype_id': self.env.ref('mail.mt_comment').id,
                    'date': message.create_date})
            # Los duplicados del almacenamiento anterior quedan en el archivo,
            # pero las otras entradas del chatter se conservan en el soporte.
            for message in old.message_ids:
                if str(message.body) not in wrappers:
                    message.write({'model': self._name, 'res_id': ticket.id})
            data.create({'module': 'xas_as_ai_agent', 'name': key,
                'model': self._name, 'res_id': ticket.id, 'noupdate': True})
            migrated += 1
        return migrated

    @api.model
    def _configured_access_minutes(self):
        # La base administradora atiende peticiones desde varios procesos Odoo.
        # La caché de get_param puede conservar el valor anterior en otro proceso.
        self.env.cr.execute(
            'SELECT value FROM ir_config_parameter WHERE key = %s',
            ('xas_tu_erp_administrator.support_access_minutes',),
        )
        row = self.env.cr.fetchone()
        value = row[0] if row else '60'
        try:
            return max(1, int(value))
        except (TypeError, ValueError):
            return 60

    def _effective_access_expiry(self):
        self.ensure_one()
        if self.xas_connected_at:
            duration = self.xas_access_duration_minutes or self._configured_access_minutes()
            connected_deadline = self.xas_connected_at + timedelta(minutes=duration)
            if self.xas_access_expires_at:
                return min(self.xas_access_expires_at, connected_deadline)
            return connected_deadline
        # Antes de conectar, el ticket sólo puede iniciarse dentro del plazo
        # configurado. Ese plazo se reinicia al establecer la primera sesión.
        return self.xas_requested_at + timedelta(
            minutes=self._configured_access_minutes()
        )

    @api.model_create_multi
    def create(self, vals_list):
        duration = self._configured_access_minutes()
        for values in vals_list:
            values.setdefault('xas_access_duration_minutes', duration)
        tickets = super().create(vals_list)
        for ticket in tickets:
            ticket._ensure_initial_message()
            if not self.env.context.get('xas_support_migration'):
                ticket._announce_support_ticket()
        return tickets

    def _ensure_initial_message(self):
        # Coder: Giovany Villarreal (giv@analytica.space)
        self.ensure_one()
        if self.xas_initial_message_id or not self.xas_requester_partner_id:
            return
        matches = self._customer_messages().filtered(lambda message:
            message.author_id == self.xas_requester_partner_id
            and html2plaintext(message.body or '').strip() == self.xas_description.strip())
        message = matches[:1]
        if not message:
            message = self.with_user(SUPERUSER_ID).message_post(
                body=Markup('<p>%s</p>') % escape(self.xas_description).replace('\n', Markup('<br/>')),
                author_id=self.xas_requester_partner_id.id, message_type='comment',
                subtype_xmlid='mail.mt_comment', notify_skip_followers=True)
            message.sudo().write({'date': self.xas_requested_at})
        self.with_user(SUPERUSER_ID).write({'xas_initial_message_id': message.id})

    def action_open_support_channel(self):
        self.ensure_one()
        self.check_access('read')
        channel = self.env.ref('xas_tu_erp_administrator.channel_general_support')
        channel.check_access('read')
        return {'type': 'ir.actions.client', 'tag': 'mail.action_discuss',
                'context': {'active_id': 'discuss.channel_%s' % channel.id},
                'params': {'active_id': 'discuss.channel_%s' % channel.id}}

    def _support_channel_summary(self):
        # Coder: Giovany Villarreal (giv@analytica.space)
        self.ensure_one()
        instance = self.xas_instance_id
        requested = fields.Datetime.context_timestamp(self.with_context(tz='America/Mexico_City'), self.xas_requested_at)
        description = ' '.join((self.xas_description or '').split())
        if len(description) > 240:
            description = description[:240].rsplit(' ', 1)[0] + '…'
        state = dict(self._fields['xas_state'].selection).get(self.xas_state, self.xas_state)
        if self.xas_state == 'open' and self.xas_support_user_id:
            state = 'En atención por mensajes'
        available = not self.xas_support_user_id and self.xas_state == 'open'
        return Markup('<div class="xas_support_notice %s">'
            '<p class="xas_support_heading">Nuevo ticket de soporte</p>'
            '<p class="xas_support_title"><a href="/odoo/xas.tuerp.support.request/%s" '
            'data-oe-model="xas.tuerp.support.request" data-oe-id="%s">#%s · %s</a></p>'
            '<p class="xas_support_highlights"><span class="xas_support_status xas_support_status_%s">Estado: %s</span> '
            '<span class="xas_support_owner">Responsable: %s</span></p>'
            '<div class="xas_support_details">'
            '<div><span class="xas_support_label">Base</span><span class="xas_support_value">%s</span></div>'
            '<div><span class="xas_support_label">Negocio</span><span class="xas_support_value">%s</span></div>'
            '<div class="xas_support_requester"><span class="xas_support_label">Solicitante</span>'
            '<span class="xas_support_value">%s</span><span class="xas_support_login">%s</span></div>'
            '<div><span class="xas_support_label">Fecha de solicitud</span><span class="xas_support_value">%s</span>'
            '<span class="xas_support_login">Hora de México</span></div>'
            '<div><span class="xas_support_label">Plan</span><span class="xas_support_value">%s</span></div>'
            '<div><span class="xas_support_label">Prioridad</span><span class="xas_support_value">%s</span></div>'
            '</div><div class="xas_support_problem"><span class="xas_support_label">Problema reportado</span>'
            '<p>%s</p></div></div>') % (
                'xas_support_available' if available else '', self.id, self.id, self.id,
                self.xas_subject, 'assigned' if self.xas_state == 'open' and self.xas_support_user_id else self.xas_state,
                state, self.xas_support_user_id.name or 'Disponible para tomar', instance.xas_database_name or 'Sin base vinculada',
                instance.xas_business_name or 'Sin negocio vinculado', self.xas_requested_by_name or 'Sin nombre',
                self.xas_requested_by_login or 'Sin usuario', requested.strftime('%d/%m/%Y %H:%M'),
                self.xas_plan or 'Sin plan', self.xas_priority, description)

    def _refresh_channel_notice(self):
        for ticket in self:
            message = ticket.xas_channel_notice_id
            if message and message.model == 'discuss.channel':
                channel = self.env['discuss.channel'].browse(message.res_id)
                channel.sudo()._message_update_content(message.sudo(), body=ticket._support_channel_summary())

    def take_support_from_channel(self):
        self.ensure_one()
        self.action_take_ticket()
        return {'body': str(self.xas_channel_notice_id.body or '')}

    def _announce_support_ticket(self):
        self.ensure_one()
        channel = self.env.ref('xas_tu_erp_administrator.channel_general_support', raise_if_not_found=False)
        if channel and not self.xas_channel_notice_id:
            channel.sudo()._subscribe_users_automatically()
            message = channel.sudo().message_post(body=self._support_channel_summary(),
                message_type='comment', subtype_xmlid='mail.mt_comment')
            if message:
                self.with_user(SUPERUSER_ID).write({'xas_channel_notice_id': message.id})

    def _revoke_pending_tokens(self):
        """Elimina enlaces de soporte pendientes en la base del cliente."""
        for support_request in self:
            if not support_request.xas_instance_id:
                continue
            try:
                with Registry(support_request.xas_instance_id.xas_database_name).cursor() as cursor:
                    target_env = api.Environment(cursor, SUPERUSER_ID, {})
                    tokens = target_env['xas.tuerp.access.token'].sudo().search([
                        ('xas_used', '=', False),
                        ('xas_requested_by', '=like', 'support:%s:%%' % support_request.id),
                    ])
                    tokens.unlink()
                    cursor.commit()
            except Exception:
                _logger.exception(
                    'No fue posible revocar tokens del soporte %s.', support_request.id,
                )

    def _expire_access(self):
        for support_request in self.filtered(lambda item: item.xas_state in ('authorized', 'in_progress')):
            support_request.write({
                'xas_state': 'expired',
                'xas_closed_at': fields.Datetime.now(),
            })
            support_request._revoke_pending_tokens()
            body = 'El acceso temporal del técnico %s venció y fue revocado.' % (
                support_request.xas_support_user_id.name
            )
            author_id = self.env.user.partner_id.id
            support_request.sudo().message_post(body=body, author_id=author_id)
            if support_request.xas_instance_id:
                support_request.xas_instance_id.sudo().message_post(
                    body=body, author_id=author_id,
                )

    def _ensure_access_available(self):
        self.ensure_one()
        self._check_assigned_technician()
        if self.xas_state not in ('authorized', 'in_progress'):
            raise ValidationError('Esta autorización de soporte ya no está vigente.')
        now = fields.Datetime.now()
        if now >= self._effective_access_expiry():
            raise ValidationError(
                'El tiempo autorizado para este soporte terminó. El cliente debe crear una nueva solicitud.'
            )
        return True

    def _activate_client_access(self, database_name, technician_login):
        """Inicia el plazo sólo cuando la base cliente consume el enlace válido."""
        self.ensure_one()
        if self.env.uid != SUPERUSER_ID:
            raise AccessError('Sólo el servicio interno puede iniciar el acceso de soporte.')
        # Dos enlaces abiertos a la vez no deben reiniciar el plazo ni crear
        # sesiones con vencimientos distintos.
        self.env.cr.execute(
            'SELECT id FROM xas_tuerp_support_request WHERE id = %s FOR UPDATE',
            (self.id,),
        )
        self.invalidate_recordset([
            'xas_state', 'xas_connected_at', 'xas_access_expires_at',
            'xas_access_duration_minutes',
        ])
        if (
            not self.xas_instance_id
            or self.xas_instance_id.xas_database_name != database_name
            or self.xas_support_user_id.login != technician_login
            or self.xas_state not in ('authorized', 'in_progress')
        ):
            raise AccessError('La autorización de soporte no corresponde a esta instancia.')
        now = fields.Datetime.now()
        if now >= self._effective_access_expiry():
            raise ValidationError('La autorización de soporte ya no está vigente.')
        if not self.xas_connected_at:
            duration = self._configured_access_minutes()
            self.write({
                'xas_state': 'in_progress',
                'xas_connected_at': now,
                'xas_access_duration_minutes': duration,
                'xas_access_expires_at': now + timedelta(minutes=duration),
            })
            self.sudo().message_post(
                body='El técnico %s ingresó a la base cliente como %s. El acceso vence el %s.' % (
                    self.xas_support_user_id.name,
                    self.xas_target_login or 'usuario interno',
                    fields.Datetime.to_string(self.xas_access_expires_at),
                ),
                author_id=self.xas_support_user_id.partner_id.id,
            )
        return self._effective_access_expiry()

    @api.model
    def _cron_expire_support_accesses(self):
        expired = self.sudo().search([
            ('xas_state', 'in', ('authorized', 'in_progress')),
        ]).filtered(lambda item: item._effective_access_expiry() <= fields.Datetime.now())
        expired._expire_access()

    def action_open_instance(self):
        """Abre el selector de usuario usando la autorización de este ticket."""
        self.ensure_one()
        if not self.xas_instance_id:
            raise ValidationError('La instancia de este soporte ya fue eliminada.')
        self._check_assigned_technician()
        self._ensure_access_available()
        wizard = self.env['xas.tuerp.instance.user.wizard'].create_for_instance(
            self.xas_instance_id, self,
        )
        return {
            'type': 'ir.actions.act_window',
            'name': 'Seleccionar usuario',
            'res_model': 'xas.tuerp.instance.user.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_done(self):
        for request in self:
            request._check_assigned_technician()
            if request.xas_state not in ('open', 'waiting_access', 'in_progress', 'authorized', 'expired'):
                raise ValidationError('Esta solicitud ya no se puede finalizar.')
            instance = request.xas_instance_id.sudo()
            support_user_name = request.xas_support_user_id.name
            result = request.xas_resolution or request.xas_work_summary or 'Sin observaciones adicionales.'
            request.write({'xas_state': 'done', 'xas_closed_at': fields.Datetime.now()})
            request.sudo()._revoke_pending_tokens()
            if instance:
                instance.message_post(
                    body='Soporte finalizado por %s. Resultado: %s' % (
                        support_user_name,
                        result,
                    ),
                    author_id=self.env.user.partner_id.id,
                )
        return {
            'type': 'ir.actions.act_window',
            'name': 'Historial de soportes',
            'res_model': 'xas.tuerp.support.request',
            'view_mode': 'list,form',
            'target': 'current',
        }

    def action_cancel(self):
        for request in self:
            if not (self.env.user == request.xas_support_user_id or self.env.user.has_group('base.group_system')):
                raise AccessError('No tienes permiso para cancelar esta solicitud.')
            instance = request.xas_instance_id.sudo()
            request.write({'xas_state': 'cancelled', 'xas_closed_at': fields.Datetime.now()})
            request.sudo()._revoke_pending_tokens()
            if instance:
                instance.message_post(
                    body='Solicitud de soporte cancelada por %s.' % self.env.user.name,
                    author_id=self.env.user.partner_id.id,
                )
        return {
            'type': 'ir.actions.act_window',
            'name': 'Historial de soportes',
            'res_model': 'xas.tuerp.support.request',
            'view_mode': 'list,form',
            'target': 'current',
        }
