# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

import werkzeug.exceptions

from odoo import http
from odoo.addons.web.controllers.home import Home
from odoo.http import request


class CustomHome(Home):
    @staticmethod
    def _backend_route_prefix():
        if not request.db:
            return 'tu_erp'
        return (
            request.env['ir.config_parameter'].sudo().get_param(
                'xas_tu_erp_base.backend_route_prefix',
                'tu_erp',
            )
            or 'tu_erp'
        ).strip().strip('/').lower()

    @http.route()
    def web_client(self, s_action=None, **kw):
        """Convierte la ruta nativa en la ruta de marca sin invalidar enlaces previos."""
        path = request.httprequest.path
        if (path == '/odoo' or path.startswith('/odoo/')) and not request.session.get('xas_native_support'):
            prefix = self._backend_route_prefix()
            suffix = path.removeprefix('/odoo')
            target = '/%s%s' % (prefix, suffix)
            query_string = request.httprequest.query_string.decode()
            if query_string:
                target = '%s?%s' % (target, query_string)
            return request.redirect(target, 302)
        return super().web_client(s_action=s_action, **kw)

    @http.route(
        ['/<string:route_prefix>', '/<string:route_prefix>/<path:subpath>'],
        type='http',
        auth='none',
    )
    def branded_web_client(self, route_prefix=None, subpath=None, s_action=None, **kw):
        """Sirve el cliente web únicamente para el alias configurado en esta base."""
        if route_prefix != self._backend_route_prefix():
            raise werkzeug.exceptions.NotFound()
        return super().web_client(s_action=s_action, **kw)
    # @http.route('/web', type='http', auth="none")
    # def web_client(self, s_action=None, **kw):
    #     res = super(CustomHome, self).web_client(s_action, **kw)

    #     # NO hacer nada aquí - la redirección debe hacerse después del login
    #     return res

    # @http.route('/web/session/authenticate', type='jsonrpc', auth="none")
    # def authenticate(self, db, login, password, base_location=None):
    #     result = super(CustomHome, self).authenticate(
    #         db, login, password, base_location
    #     )

    #     # Después de autenticar exitosamente
    #     if result.get('uid'):
    #         # Crear sesión para verificar
    #         request = http.request
    #         config_param = request.env['ir.config_parameter'].sudo()
    #         config_done = config_param.get_param('xas_tu_erp_base.config_inicial_done', False)
    #         print("config_done", config_done)

    #         if not config_done:
    #             # Agregar flag para redirigir después
    #             request.session['redirect_to_wizard'] = True

    #     return result

    # @http.route('/web/login', type='http', auth="none")
    # def web_login(self, redirect=None, **kw):
    #     response = super(CustomHome, self).web_login(redirect, **kw)

    #     # Verificar si debemos redirigir al wizard
    #     if http.request.session.uid and http.request.session.get('redirect_to_wizard'):
    #         print("http.request.session.get('redirect_to_wizard')", http.request.session.get('redirect_to_wizard'))
    #         # Limpiar la bandera
    #         http.request.session.pop('redirect_to_wizard', None)
    #         # Redirigir al wizard
    #         # return http.redirect_with_hash('/web#action=xas_tu_erp_base.config_wizard_action')
    #         wizard = request.env['initial.config.wizard'].create({})
    #         return request.redirect(f'/web#id={wizard.id}&model=initial.config.wizard&view_type=form')

    # @http.route('/tu_erp/config', type='http', auth='user', website=True)
    # def config_wizard(self):
    #     # Crear wizard directamente
    #     wizard = request.env['initial.config.wizard'].create({})

    #     return request.redirect(f'/web#id={wizard.id}&model=initial.config.wizard&view_type=form')
