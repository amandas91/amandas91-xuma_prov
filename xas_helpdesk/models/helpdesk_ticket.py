# -*- coding: utf-8 -*-

from odoo import api, fields, models


class HelpdeskTicket(models.Model):
    _name = 'xas.helpdesk.ticket'
    _description = 'Helpdesk Ticket'
    _inherit = ['portal.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'priority desc, id desc'
    _rec_names_search = ['number', 'name']
    _mail_post_access = 'read'
    _mail_thread_customer = True
    _primary_email = 'email_from'
    _systray_view = 'list'

    def _default_team_id(self):
        return self.env['xas.helpdesk.team'].search(
            [('company_id', 'in', [False, self.env.company.id])],
            limit=1,
        )

    def _default_stage_id(self):
        return self.env['xas.helpdesk.stage'].search([], limit=1)

    @api.model
    def _read_group_stage_ids(self, stages, domain):
        return self.env['xas.helpdesk.stage'].search([])

    number = fields.Char(
        string='Number',
        required=True,
        copy=False,
        readonly=True,
        default='New',
        index=True,
    )
    name = fields.Char(string='Subject', required=True, tracking=True)
    description = fields.Html()
    active = fields.Boolean(default=True)
    partner_id = fields.Many2one(
        'res.partner',
        string='Customer',
        tracking=True,
        index=True,
    )
    email_from = fields.Char(string='Email', tracking=True)
    partner_phone = fields.Char(related='partner_id.phone', readonly=True)
    team_id = fields.Many2one(
        'xas.helpdesk.team',
        string='Team',
        default=_default_team_id,
        tracking=True,
        index=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Assigned to',
        domain="[('share', '=', False)]",
        tracking=True,
        index=True,
    )
    category_id = fields.Many2one('xas.helpdesk.category', string='Category')
    tag_ids = fields.Many2many('xas.helpdesk.tag', string='Tags')
    stage_id = fields.Many2one(
        'xas.helpdesk.stage',
        string='Stage',
        default=_default_stage_id,
        group_expand='_read_group_stage_ids',
        tracking=True,
        index=True,
        copy=False,
        ondelete='restrict',
    )
    is_closed = fields.Boolean(related='stage_id.is_closed', store=True, index=True)
    priority = fields.Selection(
        [
            ('0', 'Low'),
            ('1', 'Medium'),
            ('2', 'High'),
            ('3', 'Urgent'),
        ],
        default='1',
        index=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
        index=True,
    )
    date_last_stage_update = fields.Datetime(
        string='Last Stage Update',
        default=fields.Datetime.now,
        copy=False,
        readonly=True,
    )
    closed_date = fields.Datetime(copy=False, readonly=True)

    _number_uniq = models.Constraint(
        'unique(number)',
        'The ticket number must be unique.',
    )

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        if self.partner_id:
            self.email_from = self.partner_id.email

    @api.onchange('category_id')
    def _onchange_category_id(self):
        if self.category_id.team_id:
            self.team_id = self.category_id.team_id

    @api.onchange('team_id')
    def _onchange_team_id(self):
        if self.team_id and self.team_id.user_id and not self.user_id:
            self.user_id = self.team_id.user_id

    @api.depends('name', 'number')
    def _compute_display_name(self):
        for ticket in self:
            name = ticket.name or ticket.env._('Ticket')
            ticket.display_name = f'{ticket.number} {name}' if ticket.number and ticket.number != 'New' else name

    def _compute_access_url(self):
        super()._compute_access_url()
        for ticket in self:
            ticket.access_url = f'/my/tickets/{ticket.id}'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('number', 'New') == 'New':
                vals['number'] = self.env['ir.sequence'].next_by_code('xas.helpdesk.ticket') or 'New'
            if not vals.get('email_from') and vals.get('partner_id'):
                partner = self.env['res.partner'].browse(vals['partner_id'])
                vals['email_from'] = partner.email
            if not vals.get('team_id') and vals.get('category_id'):
                category = self.env['xas.helpdesk.category'].browse(vals['category_id'])
                if category.team_id:
                    vals['team_id'] = category.team_id.id
            if not vals.get('stage_id'):
                stage = self._default_stage_id()
                if stage:
                    vals['stage_id'] = stage.id
        tickets = super().create(vals_list)
        for ticket in tickets:
            partners = ticket.partner_id | ticket.user_id.partner_id
            if partners:
                ticket.message_subscribe(partner_ids=partners.ids)
            ticket._portal_ensure_token()
        return tickets

    def write(self, vals):
        if 'stage_id' in vals:
            vals = dict(vals, date_last_stage_update=fields.Datetime.now())
            stage = self.env['xas.helpdesk.stage'].browse(vals['stage_id'])
            if stage.is_closed:
                vals.setdefault('closed_date', fields.Datetime.now())
            else:
                vals['closed_date'] = False
        res = super().write(vals)
        if 'user_id' in vals:
            for ticket in self.filtered('user_id'):
                ticket.message_subscribe(partner_ids=ticket.user_id.partner_id.ids)
        if 'partner_id' in vals:
            for ticket in self.filtered('partner_id'):
                ticket.message_subscribe(partner_ids=ticket.partner_id.ids)
        return res

    def action_preview_ticket(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'target': 'self',
            'url': self.get_portal_url(),
        }
