from odoo.exceptions import UserError
from odoo.service import db as database_service


def managed_database_exists(cursor, database_name):
    """Return whether PostgreSQL still has the managed database."""
    if not database_name:
        return False
    cursor.execute(
        "SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname = %s)",
        (database_name,),
    )
    return bool(cursor.fetchone()[0])


def drop_managed_database(database_name):
    """Elimina una base desde el flujo interno sin habilitar el gestor público."""
    internal_drop = getattr(database_service.exp_drop, '__wrapped__', None)
    if not internal_drop:
        raise UserError('La versión actual de Odoo no permite la eliminación interna de bases.')
    return internal_drop(database_name)
