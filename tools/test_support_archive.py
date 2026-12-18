# Coder: Giovany Villarreal (giv@analytica.space)
# Ejecutar mediante odoo-bin shell; revierte todos los datos de prueba.
from unittest.mock import patch
from odoo import SUPERUSER_ID
from odoo.exceptions import AccessError, ValidationError

supports = env['xas.tuerp.support.request'].with_user(SUPERUSER_ID)
original = supports.search([('xas_instance_id', '!=', False), ('xas_requested_by_login', '!=', False),
    ('xas_support_user_id', '!=', False), ('xas_requester_partner_id', '!=', False)], limit=1)
assert original
account = original.xas_instance_id
login = original.xas_requested_by_login
name = original.xas_requested_by_name
try:
    with patch.object(type(supports), '_notify_conversation', return_value=None):
        ticket = supports.with_context(mail_notify_force_send=False).create({
            'xas_subject': 'Prueba temporal de archivo personal', 'xas_description': 'No conservar',
            'xas_instance_id': account.id, 'xas_requested_by_name': name,
            'xas_requested_by_login': login, 'xas_support_user_id': original.xas_support_user_id.id,
            'xas_requester_partner_id': original.xas_requester_partner_id.id,
            'xas_support_kind': 'conversation', 'xas_state': 'open',
        })
        before = (ticket.xas_state, ticket.xas_support_kind, ticket.xas_support_user_id.id)
        dispatch = lambda operation, values, identity=login: supports._agent_dispatch(
            account, identity, name, operation, values, False)
        archived = dispatch('archive', {'ticket_id': ticket.id, 'archived': True})
        assert archived['archived'] is True
        assert supports.search([('id', '=', ticket.id)]) == ticket
        assert (ticket.xas_state, ticket.xas_support_kind, ticket.xas_support_user_id.id) == before
        assert any(item['id'] == ticket.id and item['archived'] for item in dispatch('list', {}))
        assert not any(item['id'] == ticket.id for item in dispatch('list', {}, 'otro@example.invalid'))
        try:
            dispatch('archive', {'ticket_id': ticket.id, 'archived': False}, 'otro@example.invalid')
            raise AssertionError('Otro usuario desarchivó el ticket')
        except AccessError:
            pass
        try:
            dispatch('archive', {'ticket_id': ticket.id, 'archived': 'false'})
            raise AssertionError('Aceptó un estado de archivo inválido')
        except ValidationError:
            pass
        try:
            ticket.with_user(original.xas_support_user_id).write({'xas_customer_archived': False})
            raise AssertionError('El técnico cambió la preferencia personal directamente')
        except AccessError:
            pass
        assert dispatch('archive', {'ticket_id': ticket.id, 'archived': False})['archived'] is False
        ticket.write({'xas_state': 'done'})
        assert dispatch('archive', {'ticket_id': ticket.id, 'archived': True})['archived'] is True
        assert dispatch('archive', {'ticket_id': ticket.id, 'archived': False})['state'] == 'done'
        print('ARCHIVE_OK: archivar, listar, desarchivar, tickets cerrados, permisos y estado administrativo')
finally:
    env.cr.rollback()
    print('ROLLBACK_OK: prueba sin cambios persistentes')
