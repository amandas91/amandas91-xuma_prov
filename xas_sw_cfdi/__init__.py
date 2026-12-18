from . import models
from . import controllers


def post_init_hook(env):
    central = env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
    if env.cr.dbname == central:
        for name, quantity, price in [('Inicio', 100, 1000), ('Negocio', 1000, 7500), ('Volumen', 10000, 50000)]:
            env['xas.sw.plan'].create({'name': 'Ejemplo · ' + name,
                'xas_quantity': quantity, 'xas_price': price, 'xas_demo': True})
