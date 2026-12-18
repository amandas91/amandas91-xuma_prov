"""Ejecutar sólo en una copia temporal de administración con Odoo shell."""
from unittest.mock import patch
from lxml import html
from odoo.exceptions import AccessError

assert env.cr.dbname.startswith('CODEX_TEST_SW_INSTANCE')
env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.central_db', env.cr.dbname)
instance = env['xas.tuerp.customer.instance'].search([('xas_database_name', '=', 'don-gio')], limit=1)
assert instance
before = env['xas.sw.ledger'].search_count([])
with patch('requests.request', side_effect=AssertionError('No consultar servicios externos')), \
        patch('requests.get', side_effect=AssertionError('No consultar servicios externos')), \
        patch('requests.post', side_effect=AssertionError('No consultar servicios externos')):
    result = instance.xas_stamp_summary
    tree = html.fromstring(result)
    cards = tree.xpath('//strong[contains(@class,"fs-3")]/text()')
    expected = []
    for environment in ('production','test'):
        wallets = env['xas.sw.wallet'].search([('xas_database','=','don-gio'),('xas_environment','=',environment)])
        orders = env['xas.sw.order'].search([('xas_wallet_id','in',wallets.ids),('xas_state','=','credited')])
        expected.extend([sum(orders.mapped('xas_quantity')),sum(wallets.mapped('xas_consumed')),
                         sum(wallets.mapped('xas_reserved')),sum(wallets.mapped('xas_balance'))])
    assert list(map(int,cards)) == expected
    for method, field in [('action_stamp_wallets','xas_database'),('action_stamp_orders','xas_wallet_id.xas_database'),
                          ('action_stamp_children','xas_wallet_id.xas_database'),('action_stamp_usage','xas_wallet_id.xas_database')]:
        assert getattr(instance,method)()['domain'] == [(field,'=','don-gio')]
    own_orders = env['xas.sw.order'].search([('xas_wallet_id.xas_database','=','don-gio')],order='id desc',limit=20)
    for order in own_orders:
        assert order.xas_reference in tree.text_content()
    foreign_children = env['xas.sw.child.account'].search([('xas_wallet_id.xas_database','!=','don-gio')])
    for child in foreign_children:
        if child.xas_user_id:
            assert child.xas_user_id not in tree.text_content()
    safe = str(instance._stamp_table(['Prueba'], [['<script>peligro</script>'],[0]]))
    assert '<script>' not in safe and '&lt;script&gt;' in safe and '<td>0</td>' in safe
    try:
        instance.with_user(env.ref('base.public_user')).action_stamp_orders()
    except AccessError:
        pass
    else:
        raise AssertionError('Un usuario sin permisos accedió al resumen')
# Cubrir el Selection relacionado de las cuentas hijas (es callable).
with patch('requests.request', side_effect=AssertionError('No consultar servicios externos')):
    for record in env['xas.tuerp.customer.instance'].search([]):
        content = html.fromstring(record.xas_stamp_summary)
        children = env['xas.sw.child.account'].search([
            ('xas_wallet_id.xas_database','=',record.xas_database_name)])
        for child in children:
            if child.xas_user_id:
                assert child.xas_user_id in content.text_content()
            assert child.xas_email in content.text_content()
            label = dict(child._fields['xas_environment']._description_selection(env))[child.xas_environment]
            assert label in content.text_content()
print('INSTANCE_STAMPS_ALL_BASES_WITH_RELATED_CHILD_SELECTION_OK')
assert env['xas.sw.ledger'].search_count([]) == before
print('INSTANCE_STAMPS_KPIS_ENVIRONMENTS_DATABASE_FILTERS_ESCAPE_ACCESS_READ_ONLY_OK')
env.cr.rollback()
