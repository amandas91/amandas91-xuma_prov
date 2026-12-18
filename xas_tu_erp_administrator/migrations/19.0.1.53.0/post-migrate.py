from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Activa el alias inicial y actualiza las URLs de las instancias existentes."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    params = env['ir.config_parameter'].sudo()
    prefix = (
        params.get_param('xas_tu_erp_administrator.backend_route_prefix', 'tu_erp')
        or 'tu_erp'
    ).strip().strip('/').lower()
    params.set_param('xas_tu_erp_administrator.backend_route_prefix', prefix)
    instances = env['xas.tuerp.customer.instance'].sudo().search([
        ('active', '=', True),
        ('state', 'in', ('active', 'suspended')),
    ])
    for instance in instances:
        instance._sync_backend_route_prefix(prefix)
