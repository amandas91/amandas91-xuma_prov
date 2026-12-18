# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api

from odoo.addons.xas_tu_erp_base.hooks import _configure_external_login


def migrate(cr, version):
    """Sincroniza el logout de las bases existentes con Login App."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    _configure_external_login(env)
