# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
import werkzeug.exceptions
from urllib.parse import urlencode

from odoo import fields, models
from odoo.http import request
from odoo.tools.misc import str2bool


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        result = super().session_info()
        ICP = self.env['ir.config_parameter'].sudo()
        result['tuerp_is_licensed'] = str2bool(
            ICP.get_param('xas_tu_erp_base.license_valid', 'False')
        )
        result['tuerp_backend_route_prefix'] = (
            ICP.get_param('xas_tu_erp_base.backend_route_prefix', 'tu_erp')
            or 'tu_erp'
        ).strip().strip('/').lower()
        from odoo.addons.xas_tu_erp_base.branding import (
            get_brand_name,
            get_documentation_url,
        )
        result['tuerp_brand_name'] = get_brand_name(self.env)
        result['tuerp_documentation_url'] = get_documentation_url(self.env)
        result['tuerp_native_support'] = bool(request.session.get('xas_native_support'))
        return result

    @classmethod
    def _pre_dispatch(cls, rule, args):
        super()._pre_dispatch(rule, args)
        path = request.httprequest.path
        allowed_paths = (
            '/xas/service-blocked',
            '/web/session/logout',
            '/tu-erp/logout',
            '/web/static/',
            '/web/assets/',
            '/web/image/',
            '/favicon.ico',
        )
        if path == allowed_paths[0] or any(path.startswith(item) for item in allowed_paths[1:]):
            return
        support_expires_at = request.session.get('xas_support_expires_at')
        if path != '/xas/access' and support_expires_at and (
            fields.Datetime.to_datetime(support_expires_at) <= fields.Datetime.now()
        ):
            parameters = request.env['ir.config_parameter'].sudo()
            admin_url = (
                parameters.get_param('xas_tu_erp_base.admin_url')
                or request.httprequest.host_url
            ).rstrip('/')
            admin_database = parameters.get_param(
                'xas_tu_erp_base.admin_db',
                'ADMIN_TU_ERP',
            )
            destination = '%s/web?%s' % (
                admin_url,
                urlencode({
                    'db': admin_database,
                    'support_expired': 1,
                }),
            )
            request.session.logout(keep_db=True)
            werkzeug.exceptions.abort(
                request.redirect(destination, 303, local=False)
            )
        blocked = request.env['ir.config_parameter'].sudo().get_param(
            'xas_tu_erp_base.service_blocked',
            'false',
        )
        if str(blocked).lower() in ('true', '1', 'yes'):
            werkzeug.exceptions.abort(request.redirect('/xas/service-blocked', 303))
