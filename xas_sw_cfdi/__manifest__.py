{
    'name': 'TU ERP · Timbres SW · Administración',
    'version': '19.0.2.5.1',
    'summary': 'Bolsas por base y RFC, Mercado Pago y timbrado central con SW Sapien',
    'author': 'Analytica Space',
    'license': 'LGPL-3',
    'category': 'Accounting/Localizations',
    'depends': ['l10n_mx_cfdi', 'base_setup', 'spreadsheet_dashboard'],
    'external_dependencies': {'python': ['satcfdi', 'requests', 'cryptography']},
    'data': ['security/ir.model.access.csv',
             'data/cron.xml', 'views/views.xml', 'views/demo.xml', 'views/dashboard.xml', 'views/child_account.xml'],
    'assets': {'spreadsheet.o_spreadsheet': [
        'xas_sw_cfdi/static/src/js/dashboard_help_utils.js',
        'xas_sw_cfdi/static/src/js/dashboard_help.js',
        'xas_sw_cfdi/static/src/xml/dashboard_branding.xml',
        'xas_sw_cfdi/static/src/scss/dashboard_branding.scss',
    ]},
    'post_init_hook': 'post_init_hook',
    # Instalar siempre al preparar TU ERP, sin activar aún el servicio externo.
    'auto_install': False,
    'application': True,
    'installable': True,
}
