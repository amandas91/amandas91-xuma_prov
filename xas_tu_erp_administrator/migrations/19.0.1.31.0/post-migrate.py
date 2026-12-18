# -*- coding: utf-8 -*-

from odoo import api, fields, SUPERUSER_ID


def migrate(cr, version):
    """Inicia un plazo completo para suscripciones ya vencidas y elegibles."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    Instance = env['xas.tuerp.customer.instance'].sudo()
    basic_plan = Instance._basic_plan()
    if not basic_plan:
        return
    accounts = Instance.search([
        ('active', '=', True),
        ('state', 'in', ('provisioning', 'active')),
        ('xas_plan_id', '=', basic_plan.id),
        ('xas_subscription_state', '=', 'trial'),
        ('xas_previous_plan_id', '!=', False),
        ('xas_previous_plan_id.xas_level', '>', basic_plan.xas_level),
        ('xas_renewal_required', '=', True),
    ])
    if accounts:
        accounts._refresh_scheduled_deletion(activity_at=fields.Datetime.now())
