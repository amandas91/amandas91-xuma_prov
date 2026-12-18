# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Configura MXN en bases sin apuntes contables y actualiza ventas heredadas."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    currency = env['res.currency'].with_context(active_test=False).search(
        [('name', '=', 'MXN')],
        limit=1,
    )
    if not currency:
        return
    if not currency.active:
        currency.active = True

    for company in env['res.company'].sudo().search([]):
        if company.currency_id == currency or company.root_id._existing_accounting():
            continue
        company.currency_id = currency
        orders = env['sale.order'].sudo().search([
            ('company_id', '=', company.id),
            ('pricelist_id', '=', False),
        ])
        orders._compute_currency_id()
