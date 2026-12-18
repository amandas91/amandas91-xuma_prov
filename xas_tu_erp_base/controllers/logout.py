# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

from urllib.parse import urlencode

from odoo import http
from odoo.addons.web.controllers.home import Home, ensure_db
from odoo.addons.web.controllers.session import Session
from odoo.http import request
from odoo.tools.misc import str2bool


class TuErpSession(Session):
    """Cierra la sesión y la devuelve al portal que corresponde."""

    def _external_login_enabled(self):
        """Solo redirige al portal externo si está activado explícitamente."""
        parameters = request.env['ir.config_parameter'].sudo()
        return str2bool(
            parameters.get_param('xas_tu_erp_base.enforce_external_login', 'False')
        )

    def _database_access_url(self, database_name):
        parameters = request.env['ir.config_parameter'].sudo()
        server_url = (
            parameters.get_param('xas_tu_erp_base.admin_url')
            or request.httprequest.host_url
        ).rstrip('/')
        return '%s/web?%s' % (server_url, urlencode({'db': database_name}))

    def _administrator_installed(self):
        return bool(request.env['ir.module.module'].sudo().search_count([
            ('name', '=', 'xas_tu_erp_administrator'),
            ('state', '=', 'installed'),
        ]))

    def _logout_destination(self):
        parameters = request.env['ir.config_parameter'].sudo()

        # Una sesión de soporte siempre debe regresar a la base administrativa.
        if (
            request.session.get('xas_support_reference')
            or request.session.get('xas_support_expires_at')
        ):
            admin_database = parameters.get_param(
                'xas_tu_erp_base.admin_db',
                'ADMIN_TU_ERP',
            )
            return self._database_access_url(admin_database)

        # La base administrativa conserva su acceso nativo de Odoo.
        if self._administrator_installed() and request.db:
            return self._database_access_url(request.db)

        # Desarrollo / local: volver al login nativo de Odoo.
        if not self._external_login_enabled():
            return '/web/login'

        login_url = parameters.get_param(
            'xas_tu_erp_base.login_url',
            'https://analyticaspace.online',
        ).rstrip('/')
        return '%s/logout?%s' % (login_url, urlencode({'from_odoo': '1'}))

    def _logout_and_redirect(self):
        destination = self._logout_destination()
        request.session.logout(keep_db=True)
        return request.redirect(destination, 303, local=destination.startswith('/'))

    @http.route()
    def logout(self, redirect=None):
        return self._logout_and_redirect()

    @http.route(
        '/tu-erp/logout',
        type='http',
        auth='none',
        methods=['GET'],
        csrf=False,
    )
    def tu_erp_logout(self, **kwargs):
        """Endpoint exclusivo para el botón de salida de TU ERP."""
        return self._logout_and_redirect()


class TuErpHome(Home):
    """Login nativo por defecto; portal externo solo si se activa el parámetro."""

    @http.route()
    def web_login(self, redirect=None, **kw):
        # La ruta se ejecuta con auth="none"; primero se debe seleccionar la
        # base para que el entorno y sus parámetros estén disponibles.
        ensure_db()
        parameters = request.env['ir.config_parameter'].sudo()
        administrator_installed = request.env['ir.module.module'].sudo().search_count([
            ('name', '=', 'xas_tu_erp_administrator'),
            ('state', '=', 'installed'),
        ])
        enforce_external = str2bool(
            parameters.get_param('xas_tu_erp_base.enforce_external_login', 'False')
        )
        if (
            enforce_external
            and not administrator_installed
            and request.httprequest.method == 'GET'
            and not request.session.uid
        ):
            login_url = parameters.get_param(
                'xas_tu_erp_base.login_url',
                'https://analyticaspace.online',
            ).rstrip('/')
            return request.redirect('%s/login' % login_url, 303, local=False)
        return super().web_login(redirect=redirect, **kw)
