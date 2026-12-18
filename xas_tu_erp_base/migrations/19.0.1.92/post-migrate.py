# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api

from odoo.addons.xas_tu_erp_base.hooks import _configure_public_base_url


def migrate(cr, version):
    """Corrige el dominio público usado por los enlaces y QR del Punto de Venta."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    _configure_public_base_url(env)
