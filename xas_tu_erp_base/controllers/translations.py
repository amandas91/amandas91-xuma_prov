"""Las traducciones del login son un recurso JSON, no una página traducible."""
from odoo import http
from odoo.http import request
from odoo.addons.http_routing.controllers.main import Routing


class TuErpTranslations(Routing):
    @http.route(multilang=False)
    def get_website_translations(self, hash=None, lang=None, mods=None):
        # El login sin sesión puede enviar lang="". No redirigir este recurso
        # a /es/website/translations: interrumpe el arranque del formulario.
        # Se conservan auth, readonly y formato JSON del controlador nativo.
        return super().get_website_translations(
            hash=hash, lang=lang or request.env.lang or 'en_US', mods=mods,
        )
