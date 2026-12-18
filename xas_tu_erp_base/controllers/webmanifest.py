# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

from odoo import http
from odoo.addons.web.controllers.webmanifest import WebManifest
from odoo.addons.xas_tu_erp_base.branding import get_brand_name


class WebManifestAnalytica(WebManifest):

    def _icon_path(self):
        return 'xas_tu_erp_base/static/img/xuma-logo-oscuro-fondo.png'

    def _get_webmanifest(self):
        manifest = super()._get_webmanifest()
        brand = get_brand_name(http.request.env)
        manifest['name'] = brand
        manifest['short_name'] = brand
        manifest['background_color'] = '#401BA6'
        manifest['theme_color'] = '#401BA6'
        logo = '/xas_tu_erp_base/static/img/xuma-logo-oscuro-fondo.png'
        manifest['icons'] = [
            {'src': logo, 'sizes': '192x192', 'type': 'image/png'},
            {'src': logo, 'sizes': '512x512', 'type': 'image/png'},
        ]
        return manifest
