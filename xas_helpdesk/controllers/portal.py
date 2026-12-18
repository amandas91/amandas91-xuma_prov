# -*- coding: utf-8 -*-

from markupsafe import Markup, escape

from odoo import http, _
from odoo.exceptions import AccessError, MissingError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager


class HelpdeskCustomerPortal(CustomerPortal):

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if 'ticket_count' in counters:
            Ticket = request.env['xas.helpdesk.ticket']
            values['ticket_count'] = Ticket.search_count([]) if Ticket.has_access('read') else 0
        return values

    def _ticket_get_page_view_values(self, ticket, access_token, **kwargs):
        values = {
            'page_name': 'ticket',
            'ticket': ticket,
        }
        return self._get_page_view_values(ticket, access_token, values, 'my_tickets_history', False, **kwargs)

    def _get_tickets_domain(self):
        return []

    def _get_ticket_searchbar_sortings(self):
        return {
            'date': {'label': _('Newest'), 'order': 'create_date desc, id desc'},
            'name': {'label': _('Subject'), 'order': 'name'},
            'stage': {'label': _('Stage'), 'order': 'stage_id, id desc'},
        }

    def _get_ticket_searchbar_filters(self):
        return {
            'all': {'label': _('All'), 'domain': []},
            'open': {'label': _('Open'), 'domain': [('is_closed', '=', False)]},
            'closed': {'label': _('Closed'), 'domain': [('is_closed', '=', True)]},
        }

    @http.route(['/my/tickets', '/my/tickets/page/<int:page>'], type='http', auth='user', website=True)
    def portal_my_tickets(self, page=1, date_begin=None, date_end=None, sortby=None, filterby=None, **kw):
        Ticket = request.env['xas.helpdesk.ticket']
        values = self._prepare_portal_layout_values()
        domain = self._get_tickets_domain()

        searchbar_sortings = self._get_ticket_searchbar_sortings()
        if not sortby:
            sortby = 'date'
        order = searchbar_sortings.get(sortby, searchbar_sortings['date'])['order']

        searchbar_filters = self._get_ticket_searchbar_filters()
        if not filterby:
            filterby = 'open'
        domain += searchbar_filters.get(filterby, searchbar_filters['all'])['domain']

        if date_begin and date_end:
            domain += [('create_date', '>', date_begin), ('create_date', '<=', date_end)]

        ticket_count = Ticket.search_count(domain)
        pager = portal_pager(
            url='/my/tickets',
            url_args={'date_begin': date_begin, 'date_end': date_end, 'sortby': sortby, 'filterby': filterby},
            total=ticket_count,
            page=page,
            step=self._items_per_page,
        )
        tickets = Ticket.search(domain, order=order, limit=self._items_per_page, offset=pager['offset'])
        request.session['my_tickets_history'] = tickets.ids[:100]

        values.update({
            'date': date_begin,
            'date_end': date_end,
            'tickets': tickets,
            'page_name': 'ticket',
            'default_url': '/my/tickets',
            'pager': pager,
            'searchbar_sortings': searchbar_sortings,
            'sortby': sortby,
            'searchbar_filters': searchbar_filters,
            'filterby': filterby,
        })
        return request.render('xas_helpdesk.portal_my_tickets', values)

    @http.route(['/my/tickets/<int:ticket_id>'], type='http', auth='public', website=True)
    def portal_my_ticket(self, ticket_id, access_token=None, **kw):
        try:
            ticket_sudo = self._document_check_access('xas.helpdesk.ticket', ticket_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        values = self._ticket_get_page_view_values(ticket_sudo, access_token, **kw)
        return request.render('xas_helpdesk.portal_my_ticket', values)

    @http.route(['/my/tickets/new'], type='http', auth='user', website=True, methods=['GET', 'POST'])
    def portal_ticket_new(self, **post):
        values = self._prepare_portal_layout_values()
        categories = request.env['xas.helpdesk.category'].sudo().search([])
        error = False
        error_message = False

        if request.httprequest.method == 'POST':
            name = (post.get('name') or '').strip()
            if not name:
                error = True
                error_message = _('Please enter a subject.')
            else:
                priority = post.get('priority') if post.get('priority') in ('0', '1', '2', '3') else '1'
                description_text = (post.get('description') or '').strip()
                description_html = Markup('<p>%s</p>') % Markup('<br/>').join(
                    escape(description_text).split('\n')
                ) if description_text else False

                category = request.env['xas.helpdesk.category']
                if post.get('category_id'):
                    try:
                        category = categories.filtered(lambda c: c.id == int(post['category_id']))
                    except (TypeError, ValueError):
                        category = request.env['xas.helpdesk.category']

                partner = request.env.user.partner_id
                ticket_vals = {
                    'name': name,
                    'description': description_html,
                    'partner_id': partner.id,
                    'email_from': partner.email,
                    'priority': priority,
                    'category_id': category.id if category else False,
                }
                ticket_vals['company_id'] = request.env.company.id
                ticket = request.env['xas.helpdesk.ticket'].sudo().with_company(request.env.company).create(ticket_vals)
                return request.redirect(ticket.get_portal_url())

        values.update({
            'page_name': 'new_ticket',
            'categories': categories,
            'error': error,
            'error_message': error_message,
            'name': post.get('name', ''),
            'description': post.get('description', ''),
            'priority': post.get('priority', '1'),
            'category_id': post.get('category_id'),
        })
        return request.render('xas_helpdesk.portal_ticket_new', values)
