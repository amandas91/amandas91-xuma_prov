"""Disposable client copy only; no provider calls or stamping are allowed."""
from unittest.mock import patch
from odoo.exceptions import AccessError
assert env.cr.dbname.startswith('CODEX_TEST_STAMP_PROGRESS')
invoice=env['account.move'].search([('move_type','=','out_invoice')],limit=1)
assert invoice
with patch('requests.sessions.Session.request',side_effect=AssertionError('No external calls')):
    env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.enabled','False')
    assert invoice.xas_get_cfdi_progress()=={'revision':'','message':''}
    wizard=env['xas.app.credit.confirm'].create({'funding':'stamps','reference':'account.move:%s'%invoice.id,'company_id':invoice.company_id.id,'units':0})
    with patch.object(type(invoice),'action_generate_cfdi',return_value=None) as stamp:
        result=wizard.action_confirm()
        assert stamp.call_count==1
        assert result['res_model']=='account.move' and result['res_id']==invoice.id and result['target']=='current'
    with patch.object(type(invoice),'action_generate_cfdi',side_effect=AccessError('QA rejection')):
        try:wizard.action_confirm()
        except AccessError:pass
        else:raise AssertionError('Stamp error was swallowed')
    try:invoice.with_user(env.ref('base.public_user')).xas_get_cfdi_progress()
    except AccessError:pass
    else:raise AssertionError('Public user read invoice progress')
view=invoice.get_view(env.ref('account.view_move_form').id,'form')
assert 'xas_sw_demo_mode' in view['arch']
b=env['ir.qweb']._get_asset_bundle('web.assets_backend');b.css();assert not b.css_errors;b.js()
env.cr.rollback()
print('STAMP_PROGRESS_CONFIRMATION_RETURNS_INVOICE_ERRORS_ACCESS_AND_ASSETS_OK_NO_PROVIDER')
