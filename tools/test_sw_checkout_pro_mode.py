"""Regresión de Checkout Pro con vendedor ficticio; HTTP simulado y rollback."""
from unittest.mock import patch
from odoo.exceptions import UserError
from odoo.addons.xas_sw_cfdi.models.common import payment_matches

assert env.cr.dbname == 'ADMIN_TU_ERP'
orders = env['xas.sw.order']
order = orders.search([('xas_state', '=', 'pending'), ('xas_sandbox', '=', True)], limit=1)
assert order
payment = dict(id=999999000001, status='approved', external_reference=order.xas_reference,
    currency_id='MXN', transaction_amount=float(order.xas_amount), collector_id=order.xas_collector,
    live_mode=True, transaction_amount_refunded=0)
assert not payment_matches(payment, order.xas_reference, order.xas_amount, True, order.xas_collector)
assert payment_matches(payment, order.xas_reference, order.xas_amount, True,
    order.xas_collector, verified_test_seller=True)
assert not payment_matches(dict(payment, live_mode=False), order.xas_reference, order.xas_amount,
    False, order.xas_collector, verified_test_seller=True)
config = ('APP_USR-ficticio', 'https://example.invalid', order.xas_collector, True)
with patch.object(type(orders), '_request', return_value=payment), \
        patch.object(type(orders), '_configuration', return_value=config), \
        patch.object(type(orders), '_verify_seller_environment', side_effect=UserError('Vendedor real')):
    try:
        orders._reconcile_payment(str(payment['id']))
        raise AssertionError('Se aceptó un vendedor no verificado')
    except UserError:
        pass
assert order.xas_state == 'pending'
with patch.object(type(orders), '_configuration', return_value=config), \
        patch.object(type(orders), '_verify_seller_environment') as verified:
    for changed in ({'transaction_amount': 0}, {'currency_id': 'USD'},
            {'transaction_amount_refunded': 1}, {'status': 'pending'}):
        with patch.object(type(orders), '_request', return_value=dict(payment, **changed)):
            orders._reconcile_payment(str(payment['id']))
        assert order.xas_state == 'pending'
    before = order.xas_wallet_id.xas_balance
    with patch.object(type(orders), '_request', return_value=payment):
        orders._reconcile_payment(str(payment['id']))
        orders._reconcile_payment(str(payment['id']))
    assert verified.call_args.args == (config[0], order.xas_collector, True)
    assert order.xas_state == 'credited'
    assert order.xas_wallet_id.xas_balance == before + order.xas_quantity
    assert env['xas.sw.ledger'].search_count([('xas_key', '=', 'payment:' + str(payment['id']))]) == 1
env.cr.rollback()
print('CHECKOUT_PRO_TEST_ACCOUNT_MODE_AND_SINGLE_CREDIT_OK_ROLLED_BACK')
