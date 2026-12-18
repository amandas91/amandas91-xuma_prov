"""Disposable client -> disposable central. No external payment/provider calls."""
from unittest.mock import patch
from odoo.exceptions import UserError, AccessError, RedirectWarning
assert env.cr.dbname=='xas_app_credits_client_qa'
params=env['ir.config_parameter'].sudo()
params.set_param('xas_sw_cfdi.central_db','xas_app_credits_qa')
params.set_param('xas_sw_cfdi.demo_mode','True')
params.set_param('xas_sw_cfdi.enabled','True')
env.cr.execute('UPDATE ir_cron SET active=false');env.cr.commit()
with patch('requests.sessions.Session.request',side_effect=AssertionError('External network forbidden')):
    client=env['xas.app.credit.client']
    assert not env['xas.app.credit.tariff'].search_count([]),'Central configuration copied into client'
    wizard=client.create({})
    assert wizard.environment=='Pruebas' and wizard.balance==0
    assert len(wizard.package_cards)==5
    assert wizard.package_cards[sorted(wizard.package_cards)[0]]['saving']==0
    wizard.action_refresh()
    assert wizard.balance==0 and 'table' in wizard.history and 'table' in wizard.orders_html
    try:client.with_user(env.ref('base.public_user')).action_open()
    except AccessError:pass
    else:raise AssertionError('Public user opened credits')
    view=wizard.get_view(env.ref('xas_app_credits.client_form').id,'form')
    assert 'action_configure' not in view['arch'] and 'Costos por aplicación' not in view['arch'] and 'xas_credit_package_cards' in view['arch']
    bundle=env['ir.qweb']._get_asset_bundle('web.assets_backend');bundle.css();assert not bundle.css_errors;bundle.js()
    from odoo.addons.xas_app_credits import post_init_hook
    post_init_hook(env)
    assert env.ref('xas_app_credits.menu_admin').active is False
    move=env['account.move'].search([('company_id','=',env.company.id)],limit=1)
    if not move:
        journal=env['account.journal'].search([('company_id','=',env.company.id),('type','=','general')],limit=1)
        move=env['account.move'].create({'journal_id':journal.id,'move_type':'entry'})
    confirm=env['xas.app.credit.confirm'].create({'reference':'account.move:%s'%move.id,'token':'QA-test-token','units':1,'company_id':env.company.id})
    with patch.object(type(move),'action_generate_cfdi',lambda record: {'type':'ir.actions.act_window_close','token':record.env.context.get('xas_credit_confirmation')}):
        assert confirm.action_confirm()['token']=='QA-test-token'
    confirm.reference='res.users:1'
    try: confirm.action_confirm()
    except UserError: pass
    else: raise AssertionError('Arbitrary model dispatch allowed')
    env.company.vat='EKU9003173C9'
    from odoo import api,SUPERUSER_ID
    from odoo.modules.registry import Registry
    with Registry('xas_app_credits_qa').cursor() as cr:
        central=api.Environment(cr,SUPERUSER_ID,{})
        with patch.object(type(central['xas.sw.broker']),'_stamp',return_value={'credit_confirmation':{'token':'QA-test-token','key':'account.move:%s'%move.id,'units':1}}):
            try: env['xas.sw.client']._call('stamp',env.company,key='QA',company='QA',xml=b'',sandbox=True)
            except RedirectWarning as error:
                assert error.args[3]['default_units']==1 and error.args[3]['default_company_id']==env.company.id
            else: raise AssertionError('Operation did not request confirmation')
    env.cr.rollback()
print('APP_CREDITS_CLIENT_QA_OK: client-central isolation, package metadata, no standing consent UI, operation confirmation and safe origin dispatch, history, public access denied, views/assets; no external calls')
