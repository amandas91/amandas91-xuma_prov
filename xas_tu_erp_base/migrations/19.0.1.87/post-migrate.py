# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Crea y vincula los métodos Mercado Pago en bases ya instaladas."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['pos.payment.method']._ensure_mercado_pago_methods()
