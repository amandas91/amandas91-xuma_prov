# Coder: Giovany Villarreal (giv@analytica.space)
# Ejecutar únicamente en la copia aislada indicada. No envía correos ni mensajes reales.
from datetime import timedelta
from unittest.mock import patch
from odoo import fields, SUPERUSER_ID, Command
from odoo.exceptions import AccessError, ValidationError

assert env.cr.dbname == 'xas_support_notifications_test_20261007'
supports = env['xas.tuerp.support.request'].with_user(SUPERUSER_ID)
account = env['xas.tuerp.customer.instance'].search([], limit=1)
assert account
partner = env['res.partner'].create({'name': 'Cliente de prueba', 'email': 'cliente@example.invalid'})
with patch.object(type(supports), '_notify_conversation', return_value=None):
    ticket = supports.with_context(mail_create_nosubscribe=True, mail_create_nolog=True, mail_notify_force_send=False).create({
        'xas_subject': 'Prueba de lectura', 'xas_description': 'Prueba aislada',
        'xas_instance_id': account.id, 'xas_requested_by_name': 'Cliente de prueba',
        'xas_requested_by_login': 'cliente-prueba', 'xas_requester_partner_id': partner.id,
        'xas_support_kind': 'conversation', 'xas_state': 'open'})
    dispatch = lambda operation, values={}, login='cliente-prueba': supports._agent_dispatch(account, login, 'Cliente de prueba', operation, values, False)
    ticket.message_post(body='Pregunta del cliente', author_id=partner.id, subtype_xmlid='mail.mt_comment', message_type='comment')
    note = ticket.message_post(body='Nota sólo interna', subtype_xmlid='mail.mt_note')
    assert ticket._customer_notification_status()['unread_count'] == 0
    ticket.set_customer_typing(True)
    assert 0 < ticket._customer_notification_status()['typing_remaining_ms'] <= 8000
    reply = ticket.message_post(body='Respuesta del técnico', subtype_xmlid='mail.mt_comment', message_type='comment')
    assert ticket._customer_notification_status()['unread_count'] == 1
    assert not ticket.xas_technician_typing_until
    assert any(item['id'] == ticket.id and item['unread_count'] == 1 for item in dispatch('notifications'))
    assert not any(item['id'] == ticket.id for item in dispatch('notifications', login='otro-cliente'))
    for message_id in (note.id, True, -1):
        try:
            dispatch('read', {'ticket_id':ticket.id, 'message_id':message_id})
            raise AssertionError('Lectura inválida aceptada')
        except (AccessError, ValidationError):
            pass
    try:
        dispatch('read', {'ticket_id':ticket.id, 'message_id':reply.id}, 'otro-cliente')
        raise AssertionError('Otro cliente marcó la conversación')
    except AccessError:
        pass
    later = ticket.message_post(body='Respuesta que llegó después', subtype_xmlid='mail.mt_comment', message_type='comment')
    state = dispatch('read', {'ticket_id':ticket.id, 'message_id':reply.id})
    assert state['unread_count'] == 1 and state['last_unread_id'] == later.id
    state = dispatch('read', {'ticket_id':ticket.id, 'message_id':later.id})
    assert state['unread_count'] == 0
    dispatch('read', {'ticket_id':ticket.id, 'message_id':reply.id})
    assert ticket.xas_customer_read_message_id == later.id
    ticket.set_customer_typing(True)
    ticket.write({'xas_technician_typing_until':fields.Datetime.now()-timedelta(seconds=1)})
    assert ticket._customer_notification_status()['typing_remaining_ms'] == 0
    other = env['res.users'].create({'name':'Técnico sin asignación', 'login':'typing-test', 'group_ids':[Command.set([env.ref('base.group_user').id, env.ref('xas_tu_erp_administrator.group_xas_tuerp_support').id])]})
    try:
        ticket.with_user(other).set_customer_typing(True)
        raise AssertionError('Un técnico sin asignación activó escritura')
    except AccessError:
        pass
print('UNREAD_IDENTITY_MONOTONIC_ACK_AND_TYPING_OK')
env.cr.rollback()
