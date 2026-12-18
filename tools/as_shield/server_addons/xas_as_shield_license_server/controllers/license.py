"""API HTTPS fija en ADMIN_TU_ERP; no admite seleccionar bases desde la petición."""

# Los controladores abren un cursor en ADMIN_TU_ERP. El cliente se identifica
# mediante su licencia o su firma, según la ruta. El respaldo se registra después
# de comprobar la identidad, la solicitud abierta y la integridad del paquete.
import base64
import hashlib
import io
import json
from pathlib import Path
import zipfile
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from odoo import fields
from ..delivery_crypto import xas_exchange_key, xas_open
from ..protocol import xas_canonical, xas_unb64, xas_verify_installation
from psycopg2.errors import SerializationFailure, UniqueViolation
from werkzeug.wrappers import Response
from odoo import api, http, SUPERUSER_ID
from odoo.http import request
from odoo.modules.registry import Registry
xas_headers = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}

class XasLicenseAPI(http.Controller):

    @http.route('/xas-as-shield/v1/xas_lease', type='http', auth='none', methods=['POST'], csrf=False, save_session=False)
    def xas_lease(self, **kwargs):
        """Recibe una solicitud de licencia y devuelve la decisión firmada del administrador."""
        # Procesa la solicitud en la base central y aplica los controles del emisor de licencias.
        if request.httprequest.content_length is None or request.httprequest.content_length > 4096:
            return Response(status=413, headers=xas_headers)
        try:
            xas_data = json.loads(request.httprequest.get_data(cache=False))
        except (ValueError, TypeError):
            return Response(status=400, headers=xas_headers)
        for xas_attempt in range(3):
            try:
                with Registry('ADMIN_TU_ERP').cursor() as xas_cr:
                    env = api.Environment(xas_cr, SUPERUSER_ID, {})
                    if 'xas.as.shield.license.contract' not in env:
                        return Response(status=503, headers=xas_headers)
                    xas_response = env['xas.as.shield.license.contract']._xas_issue(xas_data, xas_remote_ip=request.httprequest.remote_addr)
                    xas_cr.commit()
                    return Response(json.dumps(xas_response), content_type='application/json', headers=xas_headers)
            except PermissionError:
                return Response(status=401, headers=xas_headers)
            except ValueError:
                return Response(status=400, headers=xas_headers)
            except (SerializationFailure, UniqueViolation):
                if xas_attempt == 2:
                    return Response(status=503, headers=xas_headers)

    @http.route('/xas-as-shield/v1/public-key', type='http', auth='none', methods=['GET'], save_session=False)
    def xas_public_key(self, **kwargs):
        """Publica la clave con la que los clientes verifican las firmas del administrador."""
        # Expone la parte pública para que el cliente pueda verificar las firmas.
        with Registry('ADMIN_TU_ERP').cursor() as xas_cr:
            env = api.Environment(xas_cr, SUPERUSER_ID, {})
            if 'xas.as.shield.license.contract' not in env:
                return Response(status=503, headers=xas_headers)
            xas_key = env['xas.as.shield.license.contract']._xas_public_key()
        return Response(json.dumps({'algorithm': 'Ed25519', 'xas_public_key': xas_key}), content_type='application/json', headers=xas_headers)


    @http.route('/xas-as-shield/v1/day-zero-backup', type='http', auth='none',
                methods=['POST'], csrf=False, save_session=False)
    def xas_day_zero_backup(self, **kwargs):
        """Recibe el respaldo cifrado y valida su solicitud antes de guardarlo."""
        incoming = request.httprequest
        size = incoming.content_length
        if size is None or size < 1 or size > 32 * 1024 * 1024 + 16:
            return Response(status=413, headers=xas_headers)
        metadata = incoming.headers.get('X-AS-Shield-Backup', '')
        if not metadata or len(metadata) > 8192:
            return Response(status=400, headers=xas_headers)
        try:
            data = xas_verify_installation(json.loads(xas_unb64(metadata)))
            with Registry('ADMIN_TU_ERP').cursor() as cursor:
                env = api.Environment(cursor, SUPERUSER_ID, {})
                activation = env['xas.as.shield.license.activation'].search([
                    ('xas_installation_id', '=', data['xas_installation_id']),
                    ('xas_database_id', '=', data['database_id']),
                    ('xas_day_zero_request', '=', data['request']),
                    ('xas_contract_id.xas_license_id', '=', data['license_id']),
                    ('xas_enabled', '=', True), ('xas_contract_id.xas_enabled', '=', True),
                ], limit=1)
                if not activation:
                    return Response(status=403, headers=xas_headers)
                cursor.execute('SELECT id FROM xas_as_shield_license_activation WHERE id = %s FOR UPDATE',
                               (activation.id,))
                activation.invalidate_recordset()
                if not activation.xas_enabled or not activation.xas_contract_id.xas_enabled:
                    return Response(status=403, headers=xas_headers)
                if activation.xas_day_zero_received_request == data['request']:
                    return Response(status=204, headers=xas_headers)
                if activation._xas_pending_backup() != data['request']:
                    return Response(status=409, headers=xas_headers)
                ciphertext = incoming.get_data(cache=False)
                if hashlib.sha256(ciphertext).hexdigest() != data['sha256']:
                    return Response(status=400, headers=xas_headers)
                context = xas_canonical(['day-zero-backup-v1', data['request'],
                                         data['xas_installation_id'], data['database_id']])
                key = xas_open(xas_exchange_key(activation.xas_contract_id._xas_signing_key()),
                               data['box'], context)
                payload = AESGCM(key).decrypt(xas_unb64(data['nonce']), ciphertext, context)
                with zipfile.ZipFile(io.BytesIO(payload)) as package:
                    names = package.namelist()
                    if ('inventario.json' not in names or 'addons.zip' not in names
                            or not any(name.startswith('bases/') for name in names)
                            or sum(item.file_size for item in package.infolist()) > len(payload)
                            or package.testzip() is not None):
                        return Response(status=400, headers=xas_headers)
                activation.write({'xas_day_zero_backup': base64.b64encode(payload),
                                  'xas_day_zero_received': fields.Datetime.now(),
                                  'xas_day_zero_received_request': data['request'],
                                  'xas_day_zero_digest': hashlib.sha256(payload).hexdigest()})
                cursor.commit()
            return Response(status=204, headers=xas_headers)
        except (ValueError, KeyError, TypeError, InvalidTag, zipfile.BadZipFile):
            return Response(status=400, headers=xas_headers)


    @http.route('/xas-as-shield/admin/deliveries/<int:delivery_id>/zip',
                type='http', auth='user', methods=['GET'])
    def xas_download_delivery_zip(self, delivery_id):
        """Sirve el archivo publicado a usuarios autorizados de ADMIN."""
        env = request.env
        if env.cr.dbname != 'ADMIN_TU_ERP' or not env.user.has_group('base.group_system'):
            return request.not_found()
        delivery = env['xas.as.shield.sftp.file'].browse(delivery_id).exists()
        if not delivery:
            return request.not_found()
        delivery.check_access('read')
        # La ruta sale del registro y del depósito configurado. No se acepta
        # una ruta del navegador y se descartan enlaces dentro del depósito.
        path = Path(delivery.xas_server_path or '')
        try:
            if (not path.is_absolute() or path.parent.is_symlink() or path.is_symlink()
                    or not path.is_file()):
                return request.not_found()
            size = path.stat().st_size
        except OSError:
            return request.not_found()
        # Stream envía los bytes existentes con el nombre versionado. Evita
        # recalcular el ZIP o guardarlo como otro adjunto en PostgreSQL.
        stream = http.Stream(type='path', path=str(path), mimetype='application/zip',
                             download_name=delivery.xas_filename, size=size, public=False)
        response = stream.get_response(as_attachment=True, max_age=0)
        response.headers['Cache-Control'] = 'private, no-store'
        return response
