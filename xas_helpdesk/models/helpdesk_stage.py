# -*- coding: utf-8 -*-

from odoo import fields, models


class HelpdeskStage(models.Model):
    _name = 'xas.helpdesk.stage'
    _description = 'Helpdesk Stage'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    fold = fields.Boolean(string='Folded in Kanban')
    is_closed = fields.Boolean(
        string='Closed Stage',
        help='Tickets in this stage are considered closed.',
    )
    description = fields.Text(translate=True)
