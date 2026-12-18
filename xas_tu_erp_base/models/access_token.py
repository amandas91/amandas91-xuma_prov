# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

from odoo import fields, models


class TuErpAccessToken(models.Model):
    _name = 'xas.tuerp.access.token'
    _description = 'Token temporal de acceso TU ERP'
    _order = 'create_date desc'

    xas_token_hash = fields.Char(string='Hash del token', required=True, index=True, copy=False)
    xas_user_id = fields.Many2one('res.users', string='Usuario', required=True, ondelete='cascade')
    xas_expires_at = fields.Datetime(string='Vencimiento', required=True, index=True)
    xas_used = fields.Boolean(string='Utilizado', default=False, index=True)
    xas_used_at = fields.Datetime(string='Fecha de uso', readonly=True)
    xas_requested_by = fields.Char(string='Solicitado por', readonly=True)
    xas_support_expires_at = fields.Datetime(
        string='Vencimiento del soporte', readonly=True, index=True,
    )
    xas_native_support = fields.Boolean(string='Interfaz nativa para soporte', readonly=True)
