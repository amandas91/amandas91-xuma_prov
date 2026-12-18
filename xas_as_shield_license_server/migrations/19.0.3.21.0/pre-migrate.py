"""Desvincula las filas temporales antes de convertirlas en fichas persistentes."""

# Odoo corre esta migración antes de cargar los modelos de esta versión.
# La desvinculación previa prepara los registros heredados para el cambio de esquema.


def migrate(cr, version):
    """Conserva una ficha por archivo y evita que el inventario temporal la borre."""
    cr.execute("""
        ALTER TABLE xas_as_shield_sftp_file ALTER COLUMN xas_inventory_id DROP NOT NULL;
        DELETE FROM xas_as_shield_sftp_file WHERE xas_project IS NULL OR xas_filename IS NULL;
        DELETE FROM xas_as_shield_sftp_file old
        USING xas_as_shield_sftp_file recent
        WHERE old.xas_project = recent.xas_project AND old.xas_filename = recent.xas_filename
          AND old.id < recent.id;
        UPDATE xas_as_shield_sftp_file SET xas_inventory_id = NULL;
    """)
