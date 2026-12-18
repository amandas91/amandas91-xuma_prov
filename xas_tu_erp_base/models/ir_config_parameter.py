# -*- coding: utf-8 -*-

from odoo import api, models

from odoo.addons.xas_tu_erp_base.branding import sync_brand_parameters


class IrConfigParameter(models.Model):
    _inherit = 'ir.config_parameter'

    @api.model
    def _tuerp_sync_brand_name(self):
        return sync_brand_parameters(self.env)
