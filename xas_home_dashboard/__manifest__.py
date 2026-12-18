# -*- coding: utf-8 -*-
{
    'name': 'Home Dashboard',
    'version': '19.0.1.0.64',
    'category': 'Productivity',
    'summary': 'Panel de inicio personalizado con información del usuario',
    'description': """
        Home Dashboard
        ==============
        
        Módulo que proporciona una página de inicio personalizada que muestra:
        - Información del usuario actual
        - Panel de bienvenida
        - Accesos rápidos
        - Diseño moderno y responsive
        - Cambio de diseño de Apss
        
        Características:
        - Se establece como página de inicio por defecto
        - Muestra datos del usuario logueado
        - Interfaz limpia y profesional

    """,
    'author': 'Analytica Space',
    'website': 'https://www.analytica.space',
    'license': 'LGPL-3',
    'depends': [
        'web',
        'base',
        'xas_tu_erp_base',
        'sale_management',
        'purchase',
        'stock',
        'point_of_sale',
        'account',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/home_dashboard_menu.xml',
        'views/login_layout.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'xas_home_dashboard/static/src/scss/login.scss',
        ],
        'web.assets_backend': [
            #HTML
            'xas_home_dashboard/static/src/xml/home_dashboard_templates.xml',
            'xas_home_dashboard/static/src/xml/module_dashboard.xml',
            'xas_home_dashboard/static/src/xml/global_header.xml',
            #SCSS
            'xas_home_dashboard/static/src/scss/theme_black.scss',
            'xas_home_dashboard/static/src/scss/pos_theme.scss',
            'xas_home_dashboard/static/src/scss/home_dashboard.scss',
            'xas_home_dashboard/static/src/scss/global_theme.scss',
            'xas_home_dashboard/static/src/scss/apps_icons.scss',
            #JS
            'xas_home_dashboard/static/src/js/home_dashboard.js',
            'xas_home_dashboard/static/src/js/module_dashboard.js',
            'xas_home_dashboard/static/src/js/user_menu_custom.js',
            'xas_home_dashboard/static/src/js/global_header.js',
            'xas_home_dashboard/static/src/scss/native_support.scss',
        ],
    },
    'installable': True,
    'application': True,
    'auto_install': True,
    'sequence': 1,
}
