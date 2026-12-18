# Coder: Giovany Villarreal (giv@analytica.space)
from urllib.parse import urlencode

from odoo import http, fields
from odoo.http import request


class TourPreviewLanding(http.Controller):
    @http.route('/tu-erp/tour-validation', type='http', auth='user', methods=['GET'])
    def validation(self, **kwargs):
        if (not request.db.startswith('xas-tour-preview')
                or request.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.is_tour_sandbox') != 'True'
                or request.env.user.login != 'xas-tour-reviewer'
                or not str(request.session.get('xas_support_reference', '')).startswith('tour-browser:')
                or not request.session.get('xas_support_expires_at')
                or fields.Datetime.to_datetime(request.session['xas_support_expires_at']) <= fields.Datetime.now()):
            return request.not_found()
        request.session.pop('xas_help_preview', None)
        request.session['xas_help_validation'] = True
        return request.redirect('/tu_erp')

    @http.route('/tu-erp/tour-preview', type='http', auth='user', methods=['GET'])
    def preview(self, tour=None, **kwargs):
        if (not request.db.startswith('xas-tour-preview')
                or request.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.is_tour_sandbox') != 'True'
                or request.env.user.login != 'xas-tour-reviewer'
                or not isinstance(tour, str) or not tour.startswith('xas_guided_draft_')):
            return request.not_found()
        record = request.env['web_tour.tour'].search([('name', '=', tour), ('custom', '=', True)], limit=1)
        if not record:
            return request.not_found()
        request.session['xas_help_preview'] = tour
        return request.redirect('/tu_erp?' + urlencode({'xas_preview_tour': tour}))

    @http.route('/tu-erp/tour-preview/finish', type='jsonrpc', auth='user', methods=['POST'])
    def finish(self):
        request.session.pop('xas_help_preview', None)
        return True
