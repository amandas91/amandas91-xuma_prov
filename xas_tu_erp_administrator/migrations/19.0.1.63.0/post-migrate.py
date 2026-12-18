from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Convierte el precio único anterior en precios mensual y anual editables."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    plans = env['xas.tuerp.subscription.plan'].with_context(active_test=False).search([])
    for plan in plans:
        legacy_price = plan.xas_price or 0
        values = {}
        if legacy_price and not plan.xas_monthly_price:
            values['xas_monthly_price'] = legacy_price
        if legacy_price and not plan.xas_yearly_price:
            values['xas_yearly_price'] = legacy_price * 12
        if values:
            plan.write(values)
