# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Vincula y suscribe al solicitante en tickets creados anteriormente."""
    from odoo import SUPERUSER_ID, api

    env = api.Environment(cr, SUPERUSER_ID, {})
    requests = env['xas.tuerp.support.request'].sudo().search([])
    Partner = env['res.partner'].sudo()

    for request in requests:
        requester_login = (request.xas_requested_by_login or '').strip()
        requester_email = requester_login.lower() if '@' in requester_login else False
        partner = request.xas_requester_partner_id

        if not partner and requester_email:
            partner = Partner.search([('email', '=ilike', requester_email)], limit=1)
        if not partner:
            partner = Partner.create({
                'name': request.xas_requested_by_name or requester_login or 'Cliente',
                'email': requester_email,
            })

        request.write({'xas_requester_partner_id': partner.id})
        request.message_subscribe(partner_ids=[partner.id])
