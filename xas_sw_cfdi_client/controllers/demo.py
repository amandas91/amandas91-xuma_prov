from odoo import http
from odoo.http import request
from odoo.addons.xas_tu_erp_base.controllers.tour_preview import PreviewAccessController


class DemoAccess(PreviewAccessController):
    @http.route()
    def xas_access(self, token=None, **kwargs):
        result = super().xas_access(token=token, **kwargs)
        reference = request.session.get('xas_support_reference', '')
        # El acceso acaba de autenticar la sesión; su Environment HTTP original
        # aún era anónimo. Adoptar ese usuario antes de consultar la factura.
        if result.status_code == 303 and request.session.uid:
            request.update_env(user=request.session.uid)
        if (result.status_code == 303 and request.db == 'xas-tour-preview' and request.session.uid
                and reference.startswith('sw-demo:')
                and request.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.is_tour_sandbox') == 'True'):
            invoice_id = reference.removeprefix('sw-demo:')
            invoice = request.env['account.move'].browse(int(invoice_id)).exists() if invoice_id.isdigit() else False
            if invoice and invoice.xas_sw_demo:
                invoice.check_access('read')
                request.session.pop('xas_help_preview', None)
                action = request.env.ref('account.action_move_out_invoice_type').id
                return request.redirect('/tu_erp/action-%s/%s' % (action, invoice.id))
        return result
