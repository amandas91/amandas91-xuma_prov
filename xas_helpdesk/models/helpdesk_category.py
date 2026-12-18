# -*- coding: utf-8 -*-

from odoo import fields, models


class HelpdeskCategory(models.Model):
    _name = 'xas.helpdesk.category'
    _description = 'Helpdesk Category'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    team_id = fields.Many2one(
        'xas.helpdesk.team',
        string='Default Team',
        help='Tickets created from the portal with this category are assigned to this team.',
    )
    description = fields.Text(translate=True)
