# -*- coding: utf-8 -*-

from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    """Activa los importes comerciales autorizados para Silver y Gold."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    plans = env['xas.tuerp.subscription.plan'].with_context(active_test=False)
    prices = {'silver': 500.0, 'gold': 1500.0}
    for code, price in prices.items():
        plan = plans.search([('xas_code', '=', code)], limit=1)
        if plan:
            plan.write({'xas_price': price, 'active': True})
