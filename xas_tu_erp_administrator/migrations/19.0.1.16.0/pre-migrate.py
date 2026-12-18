# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Evita colisiones mientras Odoo crea la restriccion unica de niveles."""
    cr.execute("ALTER TABLE xas_tuerp_subscription_plan ADD COLUMN IF NOT EXISTS xas_level integer")
    cr.execute("""
        UPDATE xas_tuerp_subscription_plan
           SET xas_level = CASE xas_code
               WHEN 'trial' THEN 0
               WHEN 'remove_ads' THEN 10
               ELSE id * 10 + 1000
           END
         WHERE xas_level IS NULL
    """)
