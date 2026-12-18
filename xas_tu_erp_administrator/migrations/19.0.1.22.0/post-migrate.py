# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Distingue los Checkout Pro históricos de las nuevas suscripciones."""
    cr.execute("""
        UPDATE xas_tuerp_mercado_pago_transaction
           SET xas_payment_flow = 'checkout'
         WHERE xas_preference_id IS NOT NULL
           AND xas_preapproval_id IS NULL
    """)
