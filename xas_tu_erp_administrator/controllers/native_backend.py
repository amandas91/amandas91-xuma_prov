"""Administración conserva Odoo nativo y acepta enlaces antiguos de TU ERP."""
from urllib.parse import urlencode
from odoo import http
from odoo.http import request
from odoo.addons.http_routing.controllers.main import Routing


class AdminTranslations(Routing):
    @http.route(multilang=False)
    def get_website_translations(self, hash=None, lang=None, mods=None):
        return super().get_website_translations(
            hash=hash, lang=lang or request.env.lang or 'en_US', mods=mods,
        )


class AdminNativeBackend(http.Controller):
    @http.route(['/tu_erp', '/tu_erp/<path:path>'], type='http', auth='user', methods=['GET'], readonly=True)
    def native_admin(self, path=None, **kwargs):
        destination = '/odoo' + ('/' + path if path else '')
        query = urlencode(list(request.httprequest.args.items(multi=True)))
        return request.redirect(destination + ('?' + query if query else ''), 303)
