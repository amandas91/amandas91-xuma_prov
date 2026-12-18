from odoo import models
from odoo.exceptions import UserError


class Module(models.Model):
    _inherit = 'ir.module.module'

    def _xas_check_required_sw(self):
        if not {'xas_sw_cfdi', 'xas_sw_cfdi_client'} & set(self.mapped('name')):
            return
        base = self.sudo().search([('name', '=', 'xas_tu_erp_base')], limit=1)
        if base and base.state in ('installed', 'to install', 'to upgrade') and base not in self:
            raise UserError('Los timbres SW son un componente obligatorio de TU ERP. '
                'No puedes desinstalar xas_sw_cfdi mientras TU ERP permanezca instalado. '
                'Instalado no significa que el timbrado productivo esté habilitado.')

    def button_uninstall(self):
        self._xas_check_required_sw()
        return super().button_uninstall()

    def button_immediate_uninstall(self):
        self._xas_check_required_sw()
        return super().button_immediate_uninstall()
