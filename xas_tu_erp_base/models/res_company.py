# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

import base64
import logging

from odoo import api, models
from odoo.tools.misc import file_open

_logger = logging.getLogger(__name__)


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.model
    def _tuerp_apply_analytica_logo(self):
        """Fuerza el logo Analytica en todas las compañías."""
        try:
            with file_open('xas_tu_erp_base/static/img/xuma-logo-oscuro-fondo.png', 'rb') as logo_file:
                logo_b64 = base64.b64encode(logo_file.read())
            companies = self.sudo().search([])
            if companies:
                companies.write({'logo': logo_b64})
            self.env['ir.config_parameter'].sudo().set_param('web.web_app_name', 'TU ERP')
        except Exception:
            _logger.warning("No se pudo aplicar el logo Analytica", exc_info=True)
