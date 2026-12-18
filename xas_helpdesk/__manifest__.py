# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
{
    'name': 'TU ERP Helpdesk',
    'version': '19.0.1.0.0',
    'category': 'Services/Helpdesk',
    'summary': 'Tickets de soporte con acceso desde el portal del cliente',
    'description': """
Helpdesk para Odoo Community.
=============================

Los clientes crean y siguen tickets desde el portal (/my/tickets).
El equipo interno gestiona el kanban, etapas y chatter.
    """,
    'author': 'Analytica Space',
    'website': 'https://www.analytica.space',
    'license': 'LGPL-3',
    'depends': ['mail', 'portal'],
    'data': [
        'security/helpdesk_security.xml',
        'security/ir.model.access.csv',
        'data/helpdesk_data.xml',
        'views/helpdesk_team_views.xml',
        'views/helpdesk_stage_views.xml',
        'views/helpdesk_tag_views.xml',
        'views/helpdesk_category_views.xml',
        'views/helpdesk_ticket_views.xml',
        'views/helpdesk_menus.xml',
        'views/helpdesk_portal_templates.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}
