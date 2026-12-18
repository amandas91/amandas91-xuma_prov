# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

{
    'name': 'Administrador TU ERP',
    'version': '19.0.1.75.33',
    'category': 'Administration',
    'summary': 'Administración central de cuentas, instancias y suscripciones de TU ERP',
    'description': """
Administrador TU ERP
====================

Centraliza la información de los clientes de TU ERP, las bases provisionadas
y el estado de sus suscripciones. Incluye servicios autenticados para que la
aplicación externa de registro consulte y actualice las cuentas.
    """,
    'author': 'Analytica Space',
    'maintainer': 'GIV',
    'contributors': ['ARCH'],
    'website': 'https://www.analytica.space',
    'license': 'LGPL-3',
    'sequence': 10,
    'depends': ['base', 'mail', 'base_setup', 'http_routing', 'xas_as_ai_agent'],
    'data': [
        'security/groups.xml',
        'security/rules.xml',
        'security/ir.model.access.csv',
        'data/registration_settings_data.xml',
        'data/subscription_plan_data.xml',
        'data/database_deletion_reason_data.xml',
        'data/database_expiration_mail_templates.xml',
        'data/support_cron.xml',
        'data/support_channel.xml',
        'data/mercado_pago_cron.xml',
        'views/subscription_plan_views.xml',
        'views/mercado_pago_transaction_views.xml',
        'views/mercado_pago_subscription_templates.xml',
        'views/res_config_settings_views.xml',
        'views/database_deletion_reason_views.xml',
        'views/customer_instance_views.xml',
        'views/instance_stamps.xml',
        'views/support_request_views.xml',
        'views/instance_user_wizard_views.xml',
        'views/database_delete_wizard_views.xml',
        'views/database_deletion_history_views.xml',
        'views/menu_views.xml',
        'data/premium_invitation_mail.xml',
        'data/premium_notification_email.xml',
        'views/premium_code.xml',
        'views/plan_period.xml',
        'views/instance_image.xml',
    ],
    'assets': {
        # Los estilos convierten la vista kanban nativa en un tablero compacto inspirado en gestores de ambientes.
        'web.assets_backend': [
            'xas_tu_erp_administrator/static/src/scss/environment_kanban.scss',
            'xas_tu_erp_administrator/static/src/scss/instance_image.scss',
            'xas_tu_erp_administrator/static/src/scss/premium_code.scss',
            'xas_tu_erp_administrator/static/src/js/premium_code_copy.js',
            'xas_tu_erp_administrator/static/src/xml/premium_code_copy.xml',
            'xas_tu_erp_administrator/static/src/js/support_countdown.js',
            'xas_tu_erp_administrator/static/src/js/support_conversation.js',
            'xas_tu_erp_administrator/static/src/js/support_typing.js',
            'xas_tu_erp_administrator/static/src/js/support_channel_message.js',
            'xas_tu_erp_administrator/static/src/xml/support_channel_message.xml',
            'xas_tu_erp_administrator/static/src/scss/support_conversation.scss',
            'xas_tu_erp_administrator/static/src/scss/support_countdown.scss',
            'xas_tu_erp_administrator/static/src/scss/support_request.scss',
        ],
    },
    'installable': True,
    'application': True,
    'auto_install': False,
}
