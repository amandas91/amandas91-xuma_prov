# Manifiesto que lee Odoo 17. Declara dependencias, archivos de instalación,
# recursos web y el hook que prepara el trabajador.

{'name': 'AS Shield · Licencia de esta base', 'version': '17.0.4.27.0', 'category': 'Administration', 'author': 'Analytica Space', 'license': 'LGPL-3', 'depends': ['base', 'web'], 'external_dependencies': {'python': ['cryptography', 'requests']}, 'data': ['security/ir.model.access.csv', 'views/license_views.xml', 'data/cron.xml'], 'installable': True, 'post_init_hook': 'xas_post_init_hook', 'assets': {'web.assets_backend': ['xas_as_shield_license/static/src/js/xas_access_watch.js', 'xas_as_shield_license/static/src/js/xas_day_zero.js']}}
