# Coder: Giovany Villarreal (giv@analytica.space)
from urllib.parse import urlencode
from odoo import http
from odoo.http import request
from .access import TuErpAccessController


class PreviewAccessController(TuErpAccessController):
    @http.route()
    def xas_access(self, token=None, preview_tour=None, **kwargs):
        result = super().xas_access(token=token, **kwargs)
        if (preview_tour and request.db and request.db.startswith('xas-tour-preview')
                and request.session.uid
                and request.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.is_tour_sandbox') == 'True'):
            return request.redirect('/tu-erp/tour-preview?' + urlencode({'tour': preview_tour}))
        return result
