# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Enlaza el pago historico sin anuncios con su plan central."""
    cr.execute("""
        UPDATE xas_tuerp_mercado_pago_transaction AS payment
           SET xas_plan_id = plan.id
          FROM xas_tuerp_subscription_plan AS plan
         WHERE payment.xas_benefit_code = 'remove_ads'
           AND plan.xas_code = 'remove_ads'
           AND payment.xas_plan_id IS NULL
    """)
    cr.execute("""
        UPDATE xas_tuerp_customer_instance AS instance
           SET xas_plan_id = payment.xas_plan_id,
               xas_subscription_state = 'active'
          FROM xas_tuerp_mercado_pago_transaction AS payment
         WHERE payment.xas_instance_id = instance.id
           AND payment.xas_status = 'approved'
           AND payment.xas_plan_id IS NOT NULL
           AND payment.id = (
               SELECT latest.id
                 FROM xas_tuerp_mercado_pago_transaction AS latest
                WHERE latest.xas_instance_id = instance.id
                  AND latest.xas_status = 'approved'
                  AND latest.xas_plan_id IS NOT NULL
                ORDER BY latest.xas_approved_at DESC NULLS LAST, latest.id DESC
                LIMIT 1
           )
    """)
