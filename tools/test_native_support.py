# Coder: Giovany Villarreal (giv@analytica.space)
# Ejecutar sólo en una copia aislada de administración mediante odoo-bin shell.
from datetime import timedelta
from unittest.mock import patch
from odoo import fields
from odoo.exceptions import AccessError, ValidationError

assert env.cr.dbname == 'xas_native_support_test_admin_20261002'
agent = env['xas.ai.agent']
supports = env['xas.tuerp.support.request']
account = env['xas.tuerp.customer.instance'].search([('xas_database_name', '=', 'don-gio')], limit=1)
assert account
account.write({'state': 'active', 'xas_subscription_state': 'active',
    'xas_subscription_end': fields.Date.today() + timedelta(days=30)})
plans = env[account.xas_plan_id._name]
free_plan = plans.search([('xas_level', '=', 0)], limit=1)
paid_plan = plans.search([('xas_level', '>', 0), ('xas_code', 'not in', ('trial', 'free'))], limit=1)
assert free_plan and paid_plan
account.xas_plan_id = free_plan
assert 'xas.ai.ticket' not in env and 'xas.ai.ticket.message' not in env
assert not env['ir.model'].search_count([('model', 'in', ['xas.ai.ticket', 'xas.ai.ticket.message'])])
env.cr.execute("SELECT to_regclass('xas_ai_ticket'), to_regclass('xas_ai_ticket_message')")
assert env.cr.fetchone() == (None, None)
login = 'cliente-nativo@example.invalid'
result = agent._dispatch('don-gio', login, 'Cliente nativo', 'create',
    {'subject': 'Soporte nativo', 'description': 'Necesito ayuda por mensajes'})
ticket = supports.browse(result['id'])
assert ticket.xas_instance_id == account and ticket.xas_priority == 0
assert ticket.xas_support_kind == 'conversation' and ticket.xas_state == 'open'
assert not ticket.xas_support_user_id and not ticket.xas_can_open_instance
assert not ticket.xas_countdown_deadline and not ticket.xas_connected_at
with patch.object(type(supports), '_revoke_pending_tokens', return_value=None):
    supports._cron_expire_support_accesses()
assert ticket.xas_state == 'open'
tech = env['res.users'].create({'name': 'Técnico nativo', 'login': 'test-native-tech',
    'group_ids': [(6, 0, [env.ref('xas_tu_erp_administrator.group_xas_tuerp_support').id])]})
ticket.with_user(tech).action_take_ticket()
assert ticket.xas_support_user_id == tech
try:
    ticket.with_user(tech).action_request_customer_access()
    raise AssertionError('Solicitó acceso sin orientación')
except ValidationError:
    pass
ticket.with_user(tech).message_post(body='Orientación visible', message_type='comment', subtype_xmlid='mail.mt_comment')
ticket.with_user(tech).message_post(body='Nota privada NO PUBLICAR', subtype_xmlid='mail.mt_note')
answer = agent._dispatch('don-gio', login, 'Cliente nativo', 'message',
    {'ticket_id': ticket.id, 'body': 'Respuesta cliente <script>alert(1)</script>'})
assert any('Orientación visible' in message['body'] for message in answer['messages'])
assert not any('NO PUBLICAR' in message['body'] for message in answer['messages'])
assert ticket._customer_messages()[-1].author_id == ticket.xas_requester_partner_id
assert '&lt;script&gt;' in ticket._customer_messages()[-1].body
try:
    agent._dispatch('don-gio', 'otro@example.invalid', 'Otro', 'message', {'ticket_id': ticket.id, 'body': 'No'})
    raise AssertionError('Otro cliente escribió en el soporte')
except AccessError:
    pass
ticket.with_user(tech).action_request_customer_access()
assert ticket.xas_state == 'waiting_access' and not ticket.xas_can_open_instance
try:
    agent._dispatch('don-gio', login, 'Cliente nativo', 'authorize', {'ticket_id': ticket.id, 'consent': True})
    raise AssertionError('Plan gratuito obtuvo acceso')
except ValidationError:
    pass
account.xas_plan_id = paid_plan
paid_ticket = agent._dispatch('don-gio', login, 'Cliente nativo', 'create', {'subject': 'Pagado', 'description': 'Prueba'})
assert supports.browse(paid_ticket['id']).xas_priority == paid_plan.xas_level
assert ticket._serialize_customer(True)['can_authorize']
try:
    agent._dispatch('don-gio', login, 'Cliente nativo', 'authorize', {'ticket_id': ticket.id, 'consent': False})
    raise AssertionError('Se autorizó sin consentimiento')
except ValidationError:
    pass
count = supports.search_count([])
agent._dispatch('don-gio', login, 'Cliente nativo', 'authorize', {'ticket_id': ticket.id, 'consent': True})
assert supports.search_count([]) == count
assert ticket.xas_state == 'authorized' and ticket.xas_support_kind == 'access'
assert not ticket.xas_connected_at and not ticket.xas_countdown_deadline
deadline = ticket._activate_client_access('don-gio', tech.login)
assert ticket.xas_state == 'in_progress' and ticket.xas_connected_at and deadline
try:
    agent._dispatch('don-gio', login, 'Cliente nativo', 'authorize', {'ticket_id': ticket.id, 'consent': True})
    raise AssertionError('Se reinició la autorización')
except ValidationError:
    pass
assert supports._migrate_legacy_ai_tickets() == 0
assert not env.ref('xas_as_ai_agent.tickets_menu', raise_if_not_found=False)
for mapping in env['ir.model.data'].search([('module', '=', 'xas_as_ai_agent'), ('name', '=like', 'legacy_support_%')]):
    assert mapping.model == supports._name and supports.browse(mapping.res_id).exists()
env.cr.rollback()
print('NATIVE_SUPPORT_CHATTER_SECURITY_AND_ACCESS_OK')
