# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Conserva en el chatter los correos de caducidad ya configurados."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    template_xmlids = (
        'xas_tu_erp_administrator.mail_template_database_warning',
        'xas_tu_erp_administrator.mail_template_database_final_warning',
        'xas_tu_erp_administrator.mail_template_database_deleted',
    )
    for template_xmlid in template_xmlids:
        template = env.ref(template_xmlid, raise_if_not_found=False)
        if template:
            template.sudo().write({'auto_delete': False})
