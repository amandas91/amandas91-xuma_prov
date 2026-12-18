"""Validate example migration and prevent accidental production sales."""
from unittest.mock import patch
from odoo.exceptions import UserError
from odoo.addons.xas_app_credits import seed_example_packages
assert env.cr.dbname == 'xas_app_credits_qa'
packages = env['xas.app.credit.package'].search([('name', '=like', 'Ejemplo · %')])
assert len(packages) == 5
assert {p.units: p.price for p in packages} == {100:100,250:237.5,500:450,1000:850,2500:2000}
assert all(packages.mapped('demo'))
seed_example_packages(env)
assert env['xas.app.credit.package'].search_count([('name','=like','Ejemplo · %')]) == 5
sample=packages.filtered(lambda p:p.units==250)
sample.price=240
seed_example_packages(env)
assert sample.price == 240, 'Upgrade overwrote a customized price'
wallet=env['xas.app.credit.wallet']._locked(env.cr.dbname,'production')
with patch('requests.sessions.Session.request',side_effect=AssertionError('No provider calls allowed')),patch.object(type(env['xas.sw.order']),'_configuration',return_value=('APP_USR-FAKE','https://example.invalid','42',False)):
    try:env['xas.app.credit.order']._checkout(wallet,sample)
    except UserError:pass
    else:raise AssertionError('Example sold in production')
assert 'reserva a su origen' in env['xas.sw.reconcile.wizard'].get_view(env.ref('xas_sw_cfdi.reconcile_form').id,'form')['arch']
assert 'has_packages' in env['xas.app.credit.client'].get_view(env.ref('xas_app_credits.client_form').id,'form')['arch']
env.cr.rollback()
print('APP_CREDIT_EXAMPLES_QA_OK: five demo packages, idempotent seed, custom prices preserved, production sale blocked, final views valid')
