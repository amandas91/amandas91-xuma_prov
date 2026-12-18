# -*- coding: utf-8 -*-

from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    """Completa la presentacion inicial sin sobrescribir configuraciones existentes."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    plan = env['xas.tuerp.subscription.plan'].search([('xas_code', '=', 'remove_ads')], limit=1)
    if plan:
        values = {}
        if not plan.xas_card_color:
            values['xas_card_color'] = '#20C8AD'
        if not plan.xas_features:
            values['xas_features'] = 'Navega en TU ERP sin anuncios\nMantén todas tus funciones actuales'
        if values:
            plan.write(values)
