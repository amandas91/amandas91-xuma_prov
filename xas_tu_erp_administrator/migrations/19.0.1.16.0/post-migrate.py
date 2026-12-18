# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Fija los niveles conocidos; los siguientes se administran desde el catalogo."""
    cr.execute("""
        UPDATE xas_tuerp_subscription_plan
           SET xas_level = CASE xas_code
               WHEN 'trial' THEN 0
               WHEN 'remove_ads' THEN 10
               WHEN 'silver' THEN 20
               WHEN 'gold' THEN 30
               ELSE xas_level
           END
    """)
