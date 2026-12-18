# Coder: Giovany Villarreal (giv@analytica.space)
# Sólo copia aislada. No notifica clientes ni consume el proveedor durante las pruebas simuladas.
import json
from unittest.mock import patch
from odoo import Command, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError

assert env.cr.dbname == 'xas_support_notifications_test_20261007'
supports = env['xas.tuerp.support.request'].with_user(SUPERUSER_ID)
account = env['xas.tuerp.customer.instance'].search([], limit=1)
partner = env['res.partner'].create({'name': 'Cliente de regresión', 'email': 'regression@example.invalid'})
group = env.ref('xas_tu_erp_administrator.group_xas_tuerp_support')
tech = env['res.users'].create({'name': 'Técnico regresión', 'login': 'support-regression-tech', 'group_ids': [Command.set([group.id])]})
other = env['res.users'].create({'name': 'Equipo regresión', 'login': 'support-regression-other', 'group_ids': [Command.set([group.id])]})
outsider = env['res.users'].create({'name': 'Usuario ajeno', 'login': 'support-regression-outsider', 'group_ids': [Command.set([env.ref('base.group_user').id])]})
channel = env.ref('xas_tu_erp_administrator.channel_general_support')
channel._subscribe_users_automatically()
assert tech.partner_id in channel.channel_partner_ids and other.partner_id in channel.channel_partner_ids
assert outsider.partner_id not in channel.channel_partner_ids
try:
    channel.with_user(outsider).check_access('read')
    raise AssertionError('El canal de soporte expone información a usuarios ajenos')
except AccessError:
    pass
with patch.object(type(supports), '_notify_conversation', return_value=None), patch.object(type(channel), 'message_post', return_value=env['mail.message']) as announcement:
    ticket = supports.with_context(mail_create_nosubscribe=True, mail_create_nolog=True).create({
        'xas_subject': 'Regresión soporte', 'xas_description': 'Necesito registrar un cliente <script>',
        'xas_instance_id': account.id, 'xas_requested_by_name': partner.name,
        'xas_requested_by_login': 'support-regression-customer', 'xas_requester_partner_id': partner.id,
        'xas_support_kind': 'conversation', 'xas_state': 'open'})
    assert announcement.call_count == 1 and str(ticket.id) in str(announcement.call_args.kwargs['body'])
    first = ticket.xas_initial_message_id
    assert first and first.author_id == partner and first.message_type == 'comment'
    assert first in ticket._customer_messages() and '&lt;script&gt;' in first.body
    ticket._ensure_initial_message()
    assert ticket.xas_initial_message_id == first and len(ticket._customer_messages()) == 1
    ticket.with_user(tech).action_take_ticket()
    ticket.with_user(other).check_access('read')
    assert ticket.with_user(other).get_conversation()['messages'][0]['initial']
    try:
        ticket.with_user(other).message_post(body='No debe enviarse', message_type='comment', subtype_xmlid='mail.mt_comment')
        raise AssertionError('Otro técnico contestó el ticket asignado')
    except AccessError:
        pass
    try:
        ticket.with_user(outsider).check_access('read')
        raise AssertionError('Usuario ajeno leyó tickets')
    except AccessError:
        pass
    ticket.with_user(tech).with_context(mail_notify_force_send=False).message_post(body='Respuesta del técnico', message_type='comment', subtype_xmlid='mail.mt_comment', notify_skip_followers=True)
    assert len(ticket._customer_messages()) == 2
    try:
        supports._agent_dispatch(account, 'otro-cliente', '', 'message', {'ticket_id': ticket.id, 'body': 'No'}, False)
        raise AssertionError('Otro cliente obtuvo acceso')
    except AccessError:
        pass
print('INITIAL_MESSAGE_SINGLE_HISTORY_TEAM_ACCESS_AND_PRIVATE_CHANNEL_OK')

agent = env['xas.ai.agent']
catalog = env['xas.ai.source']
approved = catalog.create({'name': 'Registrar cliente', 'xas_keywords': 'cliente contacto', 'xas_content': 'Abre Ventas, Registrar cliente. Completa el nombre y guarda.'})
approved._review('approved')
pending = catalog.create({'name': 'Registrar cliente pendiente', 'xas_content': 'No usar esta propuesta'})
rejected = catalog.create({'name': 'Registrar cliente rechazado', 'xas_content': 'No usar esta propuesta'})
rejected._review('rejected')
assert 'hola' not in agent._tokens('Hola, necesito saber cómo registrar un cliente')
for question in ['¿Cómo registrar un cliente?', 'Hola, necesito saber cómo registrar un cliente', '¿Dónde agrego un contacto?']:
    def classify(prompt, payload, **kwargs):
        refs = json.loads(payload)['references']
        assert approved.id in [ref['id'] for ref in refs]
        assert pending.id not in [ref['id'] for ref in refs] and rejected.id not in [ref['id'] for ref in refs]
        return '```json\n' + json.dumps({'ids': [approved.id]}) + '\n```'
    with patch.object(type(agent), '_complete', side_effect=classify):
        assert agent._matching_knowledge(question) == [approved]
for invalid in ['sin JSON', json.dumps({'ids': [pending.id]}), json.dumps({'ids': [True]})]:
    with patch.object(type(agent), '_complete', return_value=invalid):
        try:
            agent._matching_knowledge('Registrar cliente')
            raise AssertionError('Una clasificación inválida se trató como falta de cobertura')
        except UserError:
            pass
with patch.object(type(agent), '_complete', return_value='{"ids": []}'):
    assert not agent._matching_knowledge('Operación sin cobertura')
print('APPROVED_KNOWLEDGE_BASIC_QUESTIONS_AND_INVALID_CLASSIFICATION_OK')
env.cr.rollback()
