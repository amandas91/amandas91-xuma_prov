# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

import base64
import io
import logging

import odoo
from odoo import http
from odoo.http import request, Response
from odoo.tools.mimetypes import guess_mimetype
from odoo.tools.misc import file_path
from odoo.addons.web.controllers.binary import Binary

try:
    from werkzeug.utils import send_file
except ImportError:
    from odoo.tools._vendor.send_file import send_file

_logger = logging.getLogger(__name__)

ANALYTICA_LOGO = 'xas_tu_erp_base/static/img/xuma-logo-oscuro-fondo.png'


class BinaryAnalytica(Binary):

    def _analytica_logo_response(self):
        return http.Stream.from_path(file_path(ANALYTICA_LOGO)).get_response()

    @http.route([
        '/web/binary/company_logo',
        '/logo',
        '/logo.png',
    ], type='http', auth="none", cors="*")
    def company_logo(self, dbname=None, **kw):
        imgname = 'logo'
        imgext = '.png'
        dbname = request.db
        uid = (request.session.uid if dbname else None) or odoo.SUPERUSER_ID

        if not dbname:
            return self._analytica_logo_response()

        try:
            company = int(kw['company']) if kw and kw.get('company') else False
            if company:
                request.env.cr.execute("""
                    SELECT logo_web, write_date
                      FROM res_company
                     WHERE id = %s
                """, (company,))
            else:
                request.env.cr.execute("""
                    SELECT c.logo_web, c.write_date
                      FROM res_users u
                 LEFT JOIN res_company c
                        ON c.id = u.company_id
                     WHERE u.id = %s
                """, (uid,))
            row = request.env.cr.fetchone()
            if row and row[0]:
                image_base64 = base64.b64decode(row[0])
                image_data = io.BytesIO(image_base64)
                mimetype = guess_mimetype(image_base64, default='image/png')
                imgext = '.' + mimetype.split('/')[1]
                if imgext == '.svg+xml':
                    imgext = '.svg'
                return send_file(
                    image_data,
                    request.httprequest.environ,
                    download_name=imgname + imgext,
                    mimetype=mimetype,
                    last_modified=row[1],
                    response_class=Response,
                )
            return self._analytica_logo_response()
        except Exception:
            _logger.warning("Error retrieving company logo, using Analytica logo", exc_info=True)
            return self._analytica_logo_response()
