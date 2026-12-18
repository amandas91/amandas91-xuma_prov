"""Separación de firmas por ambiente y compatibilidad; rollback, sin red."""
assert env.cr.dbname == 'ADMIN_TU_ERP'
params = env['ir.config_parameter'].sudo()
orders = env['xas.sw.order']
params.set_param('xas_tu_erp_administrator.mp_webhook_secret', 'firma-general-ficticia')
params.set_param('xas_sw_cfdi.test.mp_webhook_secret', 'firma-prueba-ficticia')
params.set_param('xas_sw_cfdi.production.mp_webhook_secret', 'firma-productiva-ficticia')
params.set_param('xas_sw_cfdi.environment', 'test')
assert orders._webhook_secret() == 'firma-prueba-ficticia'
params.set_param('xas_sw_cfdi.environment', 'production')
assert orders._webhook_secret() == 'firma-productiva-ficticia'
params.set_param('xas_sw_cfdi.production.mp_webhook_secret', '')
assert orders._webhook_secret() == 'firma-general-ficticia'
assert params.get_param('xas_tu_erp_administrator.mp_webhook_secret') == 'firma-general-ficticia'
env.cr.rollback()
print('SW_WEBHOOK_SECRETS_ENVIRONMENT_ISOLATION_OK_ROLLED_BACK')
