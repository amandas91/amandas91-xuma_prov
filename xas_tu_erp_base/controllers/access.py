# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

import hashlib
import logging

from odoo import SUPERUSER_ID, api, fields, http
from odoo.addons.web.controllers.utils import ensure_db
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request
from odoo.modules.registry import Registry


_logger = logging.getLogger(__name__)


class TuErpAccessController(http.Controller):

    @http.route('/xas/access', type='http', auth='none', methods=['GET'], csrf=False)
    def xas_access(self, token=None, **kwargs):
        """Consume un token temporal y crea una sesión para el usuario autorizado."""
        # La primera solicitud fija la base indicada y se redirige a sí misma antes de consultar el token.
        ensure_db()
        if not token or not request.db:
            return request.not_found()
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        access_token = request.env['xas.tuerp.access.token'].sudo().search([
            ('xas_token_hash', '=', token_hash),
            ('xas_used', '=', False),
            ('xas_expires_at', '>=', fields.Datetime.now()),
        ], limit=1)
        if not access_token or access_token.xas_user_id.share:
            return request.not_found()
        if not access_token.xas_native_support and not access_token.xas_user_id.active:
            return request.not_found()
        reference = access_token.xas_requested_by or ''
        is_support = reference.startswith('support:')
        if access_token.xas_support_expires_at and access_token.xas_support_expires_at <= fields.Datetime.now():
            return request.not_found()
        if access_token.xas_native_support and (
            access_token.xas_user_id.id != SUPERUSER_ID
            or not is_support
        ):
            return request.not_found()

        support_expires_at = access_token.xas_support_expires_at
        if is_support:
            parts = reference.split(':', 2)
            if len(parts) != 3 or not parts[1].isdigit() or not parts[2]:
                return request.not_found()
            admin_db = request.env['ir.config_parameter'].sudo().get_param(
                'xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP'
            )
            try:
                with Registry(admin_db).cursor() as cursor:
                    admin_env = api.Environment(cursor, SUPERUSER_ID, {})
                    support_request = admin_env['xas.tuerp.support.request'].browse(
                        int(parts[1])
                    ).exists()
                    if not support_request:
                        return request.not_found()
                    support_expires_at = support_request._activate_client_access(
                        request.db, parts[2]
                    )
                    cursor.commit()
            except (AccessError, ValidationError):
                return request.not_found()
            except Exception:
                _logger.exception('No fue posible iniciar la sesión de soporte en %s.', request.db)
                return request.not_found()

        # Se invalida antes de crear la sesión para impedir que dos solicitudes utilicen el mismo token.
        access_token.write({
            'xas_used': True,
            'xas_used_at': fields.Datetime.now(),
            'xas_support_expires_at': support_expires_at,
        })
        request.env.cr.commit()
        request.session['pre_login'] = access_token.xas_user_id.login
        request.session['pre_uid'] = access_token.xas_user_id.id
        if support_expires_at:
            request.session['xas_support_expires_at'] = fields.Datetime.to_string(
                support_expires_at
            )
            request.session['xas_support_reference'] = reference
            request.session['xas_native_support'] = bool(access_token.xas_native_support)
        else:
            # Un acceso normal no debe heredar el límite de una sesión técnica anterior.
            request.session.pop('xas_support_expires_at', None)
            request.session.pop('xas_support_reference', None)
            request.session.pop('xas_native_support', None)
        request.session.finalize(request.env)
        return request.redirect('/odoo' if access_token.xas_native_support else '/web')
