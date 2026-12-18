def migrate(cr, version):
    # Preserve availability of existing promotions; only new codes start in draft.
    cr.execute("ALTER TABLE xas_tuerp_premium_code ADD COLUMN IF NOT EXISTS state varchar")
    cr.execute("UPDATE xas_tuerp_premium_code SET state = CASE WHEN active THEN 'confirmed' ELSE 'cancelled' END WHERE state IS NULL")
