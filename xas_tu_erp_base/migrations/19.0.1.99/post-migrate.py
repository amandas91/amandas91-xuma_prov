def migrate(cr, version):
    """Conserva el alias recibido desde Admin o establece el valor inicial."""
    cr.execute(
        """
        INSERT INTO ir_config_parameter (key, value, create_uid, write_uid, create_date, write_date)
        SELECT %s, %s, 1, 1, NOW(), NOW()
        WHERE NOT EXISTS (
            SELECT 1 FROM ir_config_parameter WHERE key = %s
        )
        """,
        (
            'xas_tu_erp_base.backend_route_prefix',
            'tu_erp',
            'xas_tu_erp_base.backend_route_prefix',
        ),
    )
