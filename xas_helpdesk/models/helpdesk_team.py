# -*- coding: utf-8 -*-

from odoo import api, fields, models


class HelpdeskTeam(models.Model):
    _name = 'xas.helpdesk.team'
    _description = 'Helpdesk Team'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    user_id = fields.Many2one(
        'res.users',
        string='Team Leader',
        domain="[('share', '=', False)]",
    )
    member_ids = fields.Many2many(
        'res.users',
        string='Team Members',
        domain="[('share', '=', False)]",
    )
    company_id = fields.Many2one(
        'res.company',
        default=lambda self: self.env.company,
    )
    description = fields.Text()
    ticket_ids = fields.One2many('xas.helpdesk.ticket', 'team_id', string='Tickets')
    ticket_count = fields.Integer(compute='_compute_ticket_count')

    @api.depends('ticket_ids', 'ticket_ids.is_closed')
    def _compute_ticket_count(self):
        Ticket = self.env['xas.helpdesk.ticket']
        for team in self:
            team.ticket_count = Ticket.search_count([
                ('team_id', '=', team.id),
                ('is_closed', '=', False),
            ])

    def action_open_tickets(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Tickets'),
            'res_model': 'xas.helpdesk.ticket',
            'view_mode': 'kanban,list,form',
            'domain': [('team_id', '=', self.id)],
            'context': {'default_team_id': self.id},
        }
