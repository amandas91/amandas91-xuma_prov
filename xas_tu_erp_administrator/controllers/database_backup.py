# Coder: Giovany Villarreal (giv@analytica.space)
import logging
from datetime import datetime

from werkzeug.exceptions import Forbidden, NotFound
from werkzeug.wrappers import Response
from werkzeug.wsgi import wrap_file

from odoo import http
from odoo.http import request, content_disposition
from odoo.service import db as database_service
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)


class TuErpDatabaseBackup(http.Controller):

    @http.route('/tu-erp/admin/instances/<int:instance_id>/backup',
                type='http', auth='user', methods=['GET'], readonly=False)
    def download_backup(self, instance_id):
        # Nunca recibe un nombre arbitrario de base ni utiliza sudo.
        if not request.env.user.has_group('base.group_system'):
            raise Forbidden()
        instance = request.env['xas.tuerp.customer.instance'].browse(instance_id).exists()
        if not instance:
            raise NotFound()
        try:
            instance._check_database_backup_access()
        except AccessError:
            raise Forbidden() from None
        except UserError:
            return request.make_response('Esta base no está disponible para respaldarla.',
                                         status=409, headers=[('Content-Type', 'text/plain; charset=utf-8')])
        try:
            # El ZIP nativo contiene dump.sql, manifest.json y el filestore.
            backup = database_service.dump_db(instance.xas_database_name, None, 'zip', True)
        except Exception:
            _logger.exception('No se pudo generar el respaldo de la instancia %s', instance.id)
            return request.make_response('No pudimos generar el respaldo. Intenta nuevamente o contacta al administrador.',
                                         status=503, headers=[('Content-Type', 'text/plain; charset=utf-8')])
        filename = '%s_%s.zip' % (instance.xas_database_name, datetime.utcnow().strftime('%Y-%m-%d_%H-%M-%S'))
        response = Response(wrap_file(request.httprequest.environ, backup), direct_passthrough=True,
                            headers=[('Content-Type', 'application/zip'),
                                     ('Content-Disposition', content_disposition(filename)),
                                     ('Cache-Control', 'no-store'),
                                     ('X-Content-Type-Options', 'nosniff')])
        response.call_on_close(backup.close)
        _logger.info('Respaldo descargado: instancia=%s administrador=%s', instance.id, request.env.uid)
        return response
