# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Prepara el campo del solicitante antes de cargar el nuevo registro."""
    # Una instalación que quedó incompleta puede tener el módulo registrado
    # sin que la tabla se haya creado todavía. En ese caso el ORM creará tanto
    # la tabla como el campo durante la carga normal del modelo.
    cr.execute("SELECT to_regclass('public.xas_tuerp_support_request')")
    if not cr.fetchone()[0]:
        return
    cr.execute(
        """
        ALTER TABLE xas_tuerp_support_request
        ADD COLUMN IF NOT EXISTS xas_requester_partner_id INTEGER
        """
    )
    cr.execute(
        """
        CREATE INDEX IF NOT EXISTS
            xas_tuerp_support_request_xas_requester_partner_id_index
        ON xas_tuerp_support_request (xas_requester_partner_id)
        """
    )
