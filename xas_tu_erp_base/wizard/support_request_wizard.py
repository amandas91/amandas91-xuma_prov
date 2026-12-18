# -*- coding: utf-8 -*-

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SupportRequestWizard(models.TransientModel):
    _name = 'xas.tuerp.support.request.wizard'
    _description = 'Solicitar soporte TU ERP'

    xas_support_login = fields.Char(string='Usuario del técnico')
    xas_subject = fields.Char(string='Asunto')
    xas_description = fields.Text(string='Descripción del problema')
    xas_ai_enabled = fields.Boolean(compute='_compute_ai_enabled')

    def _compute_ai_enabled(self):
        for wizard in self:
            wizard.xas_ai_enabled = 'xas.ai.agent' in self.env

    @api.model
    def get_chat_options(self):
        """Entrega al chat los datos generales del solicitante."""
        return {
            'requester_name': self.env.user.name,
            'ai_enabled': 'xas.ai.agent' in self.env,
        }

    @api.model
    def validate_chat_technician(self, technician_login):
        """Valida el usuario capturado sin revelar el directorio de técnicos."""
        technician = self._resolve_chat_technician(technician_login)
        return {
            'name': technician['name'],
            'login': technician['login'],
        }

    @api.model
    def submit_from_chat(self, values):
        """Crea desde el chat la misma solicitud utilizada por el asistente modal."""
        values = values or {}
        if 'xas.ai.agent' in self.env:
            return self.env['xas.ai.agent'].create_ticket(
                values.get('subject'), values.get('description'))
        technician = self._resolve_chat_technician(values.get('technician_login'))
        wizard = self.create({
            'xas_support_login': technician['login'],
            'xas_subject': values.get('subject'),
            'xas_description': values.get('description'),
        })
        return wizard._submit_support_request()

    @api.model
    def _resolve_chat_technician(self, technician_login):
        technician_login = (technician_login or '').strip()
        if not technician_login:
            raise ValidationError('Escribe el usuario correcto del técnico de soporte.')
        normalized_login = technician_login.casefold()
        matches = [
            technician
            for technician in self.env['xas.user.connection']._admin_support_users(
                self.env.cr.dbname,
            )
            if (technician.get('login') or '').strip().casefold() == normalized_login
        ]
        if not matches:
            raise ValidationError(
                'El usuario del técnico no existe. Verifica y escríbelo correctamente.'
            )
        if len(matches) > 1:
            raise ValidationError(
                'Existe más de un técnico con ese usuario. Contacta al administrador.'
            )
        return matches[0]

    @api.model
    def action_open(self):
        wizard = self.create({})
        return {
            'type': 'ir.actions.act_window',
            'name': 'Solicitar soporte',
            'res_model': self._name,
            'res_id': wizard.id,
            'view_mode': 'form',
            # El menú de usuario recibe este diccionario mediante ORM. En ese
            # flujo Odoo no completa automáticamente ``views`` como lo hace al
            # cargar una acción almacenada, por lo que debe enviarse explícito.
            'views': [(False, 'form')],
            'target': 'new',
        }

    def action_submit(self):
        result = self._submit_support_request()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Solicitud registrada',
                'message': ('Tu ticket de atención humana quedó registrado. No se autorizó acceso a tu base.'
                            if 'xas.ai.agent' in self.env else
                            'La solicitud quedó registrada y el técnico indicado ya puede atenderla.'),
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    def _submit_support_request(self):
        self.ensure_one()
        if 'xas.ai.agent' in self.env:
            return self.env['xas.ai.agent'].create_ticket(self.xas_subject, self.xas_description)
        support_login = (self.xas_support_login or '').strip()
        if not support_login:
            raise ValidationError('Escribe el usuario del técnico de soporte.')
        if not (self.xas_subject or '').strip() or not (self.xas_description or '').strip():
            raise ValidationError('Indica el asunto y la descripción del problema.')
        result = self.env['xas.user.connection']._admin_create_support_request(
            self.env.cr.dbname, {
                'support_login': support_login,
                'subject': self.xas_subject,
                'description': self.xas_description,
                'requested_by_name': self.env.user.name,
                'requested_by_login': self.env.user.login,
            },
        )
        if not result:
            raise ValidationError('Administración TU ERP no confirmó la solicitud de soporte.')
        return result


class SupportUserOption(models.TransientModel):
    _name = 'xas.tuerp.support.user.option'
    _description = 'Técnico de soporte disponible'
    _order = 'name'

    name = fields.Char(string='Técnico', required=True, readonly=True)
    xas_wizard_id = fields.Many2one(
        'xas.tuerp.support.request.wizard', required=True, ondelete='cascade', readonly=True,
    )
    xas_admin_user_id = fields.Integer(required=True, readonly=True)
