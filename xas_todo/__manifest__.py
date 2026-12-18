# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
{
    'name': 'TU ERP To-do',
    'version': '19.0.1.0.0',
    'category': 'Productivity/To-Do',
    'summary': 'Activa la app To-do de Odoo Community',
    'description': """
Instala y deja disponible la aplicación To-do nativa de Odoo Community
(`project_todo`) dentro del kit TU ERP.

No duplica modelos: las tareas personales siguen siendo `project.task`
sin proyecto asignado.
    """,
    'author': 'Analytica Space',
    'website': 'https://www.analytica.space',
    'license': 'LGPL-3',
    'depends': ['project_todo'],
    'installable': True,
    'application': False,
    'auto_install': False,
}
