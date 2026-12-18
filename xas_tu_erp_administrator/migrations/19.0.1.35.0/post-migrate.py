from odoo import SUPERUSER_ID, api


CUSTOMER_DOMAIN = 'analyticaspace.online'


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    instances = env['xas.tuerp.customer.instance'].search([])
    for instance in instances:
        database_name = (instance.xas_database_name or '').strip().lower()
        if database_name:
            instance.xas_access_url = 'https://%s.%s/web' % (
                database_name,
                CUSTOMER_DOMAIN,
            )
