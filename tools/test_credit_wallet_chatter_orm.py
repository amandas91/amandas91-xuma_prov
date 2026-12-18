"""Disposable restored admin database only; rollback every verification change."""
from uuid import uuid4
from unittest.mock import patch
from odoo.exceptions import AccessError

assert env.cr.dbname.startswith('CODEX_TEST_CREDIT_CHATTER')
assert env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db') == env.cr.dbname
wallet = env['xas.app.credit.wallet'].search([('database','=','don-gio'),('environment','=','test')],limit=1)
assert wallet
ledger = env['xas.app.credit.ledger']
old = ledger.search([])
assert old and all(e.message_id and e.message_id.model == wallet._name and e.message_id.res_id == e.wallet_id.id for e in old)
for entry in old:
    assert 'Movimiento histórico' in str(entry.message_id.body)
    assert entry.message_id.date == entry.create_date
view=wallet.get_view(env.ref('xas_app_credits.wallet_form').id,'form')
assert '<chatter' in view['arch'] and 'xas_credit_wallet_metrics' in view['arch']
before = (wallet.balance,wallet.reserved,wallet.consumed)
prefix='QA-chatter-'+uuid4().hex
with patch('requests.sessions.Session.request',side_effect=AssertionError('No external requests')):
    for index,(kind,units) in enumerate([('credit',7),('reserve',3),('consume',2),('release',1)]):
        entry=wallet._move(prefix+str(index),kind,units,'QA-ref','QA <script>actor</script>',note='QA <script>detail</script>')
        assert entry.message_id and '&lt;script&gt;' in str(entry.message_id.body)
        assert '<script>' not in str(entry.message_id.body)
        count=env['mail.message'].search_count([('model','=',wallet._name),('res_id','=',wallet.id)])
        assert wallet._move(prefix+str(index),kind,units).id == entry.id
        assert count == env['mail.message'].search_count([('model','=',wallet._name),('res_id','=',wallet.id)])
    assert (wallet.balance,wallet.reserved,wallet.consumed) == (before[0]+5,before[1],before[2]+2)
    wallet.message_post(body='QA nota interna',subtype_xmlid='mail.mt_note')
    try:wallet.write({'balance':999999})
    except AccessError:pass
    else:raise AssertionError('Direct balance writes became possible')
    wallet._write_internal({'blocked': not wallet.blocked})
    env.cr.precommit.run()
    assert env['mail.tracking.value'].search_count([('mail_message_id.model','=',wallet._name),('mail_message_id.res_id','=',wallet.id),('field_id.name','=','blocked')])
b=env['ir.qweb']._get_asset_bundle('web.assets_backend');b.css();assert not b.css_errors;b.js()
env.cr.rollback()
print('CREDIT_WALLET_CHATTER_MIGRATION_MOVEMENTS_IDEMPOTENCY_ESCAPE_TRACKING_AND_PROTECTION_OK')
