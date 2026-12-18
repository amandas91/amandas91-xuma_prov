# Coder: Giovany Villarreal (giv@analytica.space)
from unittest.mock import patch
from odoo import Command
from odoo.exceptions import ValidationError
assert env.cr.dbname == 'xas_support_notifications_test_20261007'
supports = env['xas.tuerp.support.request']
account = env['xas.tuerp.customer.instance'].search([], limit=1)
partner = env['res.partner'].create({'name':'Solicitante de prueba', 'email':'notice@example.invalid'})
group = env.ref('xas_tu_erp_administrator.group_xas_tuerp_support')
tech = env['res.users'].create({'name':'Técnico resumen', 'login':'notice-claim-tech', 'group_ids':[Command.set([group.id])]})
other = env['res.users'].create({'name':'Otro técnico resumen', 'login':'notice-claim-other', 'group_ids':[Command.set([group.id])]})
with patch.object(type(supports), '_notify_conversation', return_value=None):
    ticket = supports.with_context(mail_create_nolog=True, mail_create_nosubscribe=True).create({
        'xas_subject':'Revisión <script>', 'xas_description':'Problema de prueba ' * 40,
        'xas_instance_id':account.id, 'xas_requested_by_name':partner.name,
        'xas_requested_by_login':'notice@example.invalid', 'xas_requester_partner_id':partner.id,
        'xas_requested_at':'2026-10-07 22:00:00', 'xas_support_kind':'conversation', 'xas_state':'open',
        'xas_plan':'Plan de prueba', 'xas_priority':10})
    message = ticket.xas_channel_notice_id
    assert message and message.model == 'discuss.channel'
    assert 'xas_support_available' in message.body and '&lt;script&gt;' in message.body
    assert '07/10/2026 16:00' in message.body and 'hora de México' in message.body
    assert partner.name in message.body and 'notice@example.invalid' in message.body
    assert account.xas_database_name in message.body and 'Plan de prueba' in message.body
    assert len(message.body) < 1800
    result = ticket.with_user(tech).take_support_from_channel()
    assert ticket.xas_support_user_id == tech and tech.partner_id in ticket.message_partner_ids
    assert 'xas_support_available' not in result['body']
    assert tech.name in message.body and 'En atención por mensajes' in message.body
    try:
        ticket.with_user(other).take_support_from_channel()
        raise AssertionError('Dos técnicos reclamaron el mismo soporte')
    except ValidationError:
        pass
    ticket.write({'xas_state':'done'})
    assert 'Finalizado' in message.body and 'xas_support_available' not in message.body
print('COMPACT_ESCAPED_MEXICO_SUMMARY_SINGLE_CLAIM_AND_LIVE_STATUS_OK')
env.cr.rollback()
