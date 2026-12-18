{
 'name': 'TU ERP · Créditos de aplicaciones', 'version': '19.0.1.0.17',
 'license': 'LGPL-3', 'author': 'Analytica Space',
 'depends': ['xas_sw_cfdi', 'mail'],
 'data': ['security/ir.model.access.csv', 'data/credits.xml', 'views/credits.xml', 'views/payment_result.xml', 'views/resource_dashboard.xml'],
 'post_init_hook': 'post_init_hook',
 'assets': {'web.assets_backend': ['xas_app_credits/static/src/js/menu.js', 'xas_app_credits/static/src/js/client_controller.js', 'xas_app_credits/static/src/js/resource_dashboard.js', 'xas_app_credits/static/src/xml/resource_dashboard.xml', 'xas_app_credits/static/src/scss/resource_dashboard.scss', 'xas_app_credits/static/src/js/package_cards.js', 'xas_app_credits/static/src/xml/package_cards.xml', 'xas_app_credits/static/src/scss/credits.scss']},
 'auto_install': True,
 'installable': True, 'application': True,
}
