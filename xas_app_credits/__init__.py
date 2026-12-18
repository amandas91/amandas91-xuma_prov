from . import models, controllers


def seed_example_packages(env):
    central = env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
    if env.cr.dbname != central:
        return
    packages = env['xas.app.credit.package'].with_context(active_test=False)
    examples = [
        ('Ejemplo · Inicial', 100, 100),
        ('Ejemplo · Crecimiento', 250, 237.50),
        ('Ejemplo · Negocio', 500, 450),
        ('Ejemplo · Profesional', 1000, 850),
        ('Ejemplo · Escala', 2500, 2000),
    ]
    for name, units, price in examples:
        existing = packages.search([('name', '=', name)], limit=1)
        if not existing and units == 100:
            existing = packages.search([('name', '=', 'Ejemplo · 100 créditos'), ('demo', '=', True)], limit=1)
            if existing:
                existing.write({'name': name})
        if not existing:
            packages.create({'name': name, 'units': units, 'price': price, 'demo': True})


def post_init_hook(env):
    central = env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
    if env.cr.dbname != central:
        env.ref('xas_app_credits.menu_admin').write({'active': False})
        return
    if not env['xas.app.credit.tariff'].with_context(active_test=False).search_count([('code', '=', 'cfdi.stamp')]):
        env['xas.app.credit.tariff'].create({'name': 'Emisión de CFDI', 'code': 'cfdi.stamp', 'application': 'Timbrado', 'units': 1})
    seed_example_packages(env)
