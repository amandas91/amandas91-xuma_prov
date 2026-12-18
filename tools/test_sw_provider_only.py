"""SW obligatorio en cliente, sin timbrado ni llamadas externas; rollback."""
from unittest.mock import patch
from odoo.exceptions import UserError

assert env.cr.dbname in ('don-gio', 'tiendilex', 'xas-tour-preview')
services = env['l10n_mx_cfdi.cfdi_service']
assert not services.search_count([('provider', '!=', 'swsapien')])
with patch('requests.request', side_effect=AssertionError('Red bloqueada en regresión')):
    service = services.create({'name': 'Regresión SW obligatorio', 'provider': 'facturama', 'sandbox_mode': True})
    assert service.provider == 'swsapien'
    service.write({'provider': 'finkok'})
    assert service.provider == 'swsapien' and service.sandbox_mode
    wizard = env['xas.tuerp.certificate.setup.wizard'].create({'provider': 'facturama'})
    assert wizard.provider == 'swsapien' and wizard.xas_sw_managed
    wizard.write({'provider': 'finkok'})
    assert wizard.provider == 'swsapien'
    assert list(dict(services.fields_get(['provider'])['provider']['selection'])) == ['swsapien']
    assert list(dict(wizard.fields_get(['provider'])['provider']['selection'])) == ['swsapien']
    env['ir.config_parameter'].sudo().set_param('xas_sw_cfdi.enabled', 'False')
    assert service._sw_managed()
    try:
        env['xas.sw.client']._call('catalogue', env.company)
        raise AssertionError('Se permitió usar el servicio deshabilitado')
    except UserError as error:
        assert 'habilitado' in str(error)
env.cr.rollback()
print('SW_ONLY_CREATE_WRITE_WIZARD_DISABLED_NO_FALLBACK_OK_ROLLED_BACK')
