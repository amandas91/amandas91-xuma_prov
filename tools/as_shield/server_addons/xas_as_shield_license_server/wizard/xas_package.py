"""Asistente para recibir módulos originales y descargar la entrega protegida sin importarlos."""

# Punto de entrada de la interfaz de ADMIN. El asistente conserva el ZIP generado
# para descarga y publica la entrega firmada cuando se ejecuta la acción de publicar.
import hashlib
import os
import base64
import binascii
import json
import logging
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError

xas_logger = logging.getLogger(__name__)
# Límite del archivo ZIP en bytes antes de representarlo como Base64.
xas_limit = 50 * 1024 * 1024


class XasShieldPackage(models.TransientModel):
    _name = 'xas.as.shield.package'
    _description = 'Ofuscar módulos para Odoo 17'
    _rec_name = 'xas_filename'

    # El ZIP original y el protegido viven en el registro temporal del asistente.
    # La entrega persistente se crea únicamente al publicar el resultado.
    xas_project_id = fields.Many2one('xas.as.shield.project', string='Proyecto', ondelete='restrict')
    xas_product = fields.Char('Producto', default='mla', required=True)
    xas_upload = fields.Binary('ZIP de módulos originales', attachment=False, required=True)
    xas_filename = fields.Char('Nombre del ZIP')
    xas_output = fields.Binary('ZIP protegido', attachment=False, readonly=True)
    xas_output_filename = fields.Char('Archivo protegido', readonly=True)
    xas_summary = fields.Text('Resultado', readonly=True)
    xas_published_filename = fields.Char('Entrega publicada', readonly=True)

    @api.model
    def _xas_require_admin(self):
        """Restringe la generación y publicación a administradores de ADMIN_TU_ERP."""
        # El grupo de Odoo y el nombre de la base se comprueban en cada acción.
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Sólo un administrador puede preparar entregas protegidas.'))
        if self.env.cr.dbname != 'ADMIN_TU_ERP':
            raise UserError(_('Esta herramienta sólo está habilitada en ADMIN_TU_ERP.'))

    def xas_action_build(self):
        """Construye el ZIP cliente y muestra el resultado en el mismo asistente.

        El generador recibe los archivos como datos y prepara la entrega para
        Odoo 17. La publicación SFTP se realiza con otra acción del asistente.
        """
        self.ensure_one()
        self._xas_require_admin()
        # Odoo representa los campos Binary como Base64. Comprueba primero
        # el tamaño codificado (4 caracteres por cada 3 bytes) y luego el
        # tamaño real del ZIP después de decodificarlo.
        if not self.xas_upload or len(self.xas_upload) > (xas_limit + 2) // 3 * 4:
            raise UserError(_('Sube un ZIP de hasta 50 MB.'))
        try:
            xas_data = base64.b64decode(self.xas_upload, validate=True)
        except (ValueError, binascii.Error):
            raise UserError(_('El archivo no es válido.')) from None
        if len(xas_data) > xas_limit:
            raise UserError(_('El ZIP supera 50 MB.'))
        xas_params = self.env['ir.config_parameter'].sudo()
        # Usa el CPython 3.11 configurado en ADMIN o el disponible en PATH.
        # El bytecode se genera específicamente para el Python del cliente.
        xas_python = xas_params.get_param('xas_as_shield.python311') or shutil.which('python3.11')
        if not xas_python or not Path(xas_python).is_file():
            raise UserError(_('Falta configurar CPython 3.11 en el servidor. Solicita al técnico configurar xas_as_shield.python311.'))
        # Localiza el generador incluido junto al addon. manual.py es su
        # punto de entrada para procesar el ZIP desde el asistente.
        xas_bundle = Path(__file__).resolve().parents[1] / 'xas_generator'
        if not (xas_bundle / 'as_shield/manual.py').is_file():
            raise UserError(_('El generador no está incluido en esta instalación. Contacta a soporte.'))
        # El catálogo cliente hereda esta política pública. Incluye el código
        # del producto, la URL de ADMIN que consultará el validador y la clave
        # pública con la que podrá comprobar las respuestas firmadas.
        xas_policy = {
            # Usa el código permanente del proyecto, independientemente del ZIP.
            'xas_product': self.xas_project_id.xas_code or self.xas_product,
            'xas_server_url': xas_params.get_param('xas_as_shield.public_url', 'https://tuerp.analyticaspace.online'),
            'xas_integrity_required': True,
            'xas_public_key': self.env['xas.as.shield.license.contract']._xas_public_key(),
        }
        # El constructor recibe la clave maestra solo en su proceso. El ZIP y
        # la política pública no contienen el secreto.
        xas_product = xas_policy['xas_product']
        try:
            master = self.env['xas.as.shield.license.contract']._xas_delivery_master(xas_product, create=True)
        except ValueError as error:
            raise UserError(_('El código del producto no es válido.')) from error
        # El sufijo se deriva del código de producto con SHA-256. El
        # generador usa ese mismo nombre para leer la clave desde su entorno.
        variable = 'XAS_SHIELD_KEY_' + hashlib.sha256(xas_product.encode()).hexdigest()[:24].upper()
        build_env = dict(os.environ, **{variable: master.hex()})
        # Invoca solo el generador, sin intérprete de comandos ni importación del ZIP.
        xas_runner = "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('as_shield.manual',run_name='__main__')"
        # Cada ejecución tiene su propio directorio. Al salir del bloque
        # se eliminan el ZIP de entrada, la política y los archivos generados.
        with tempfile.TemporaryDirectory(prefix='xas-shield-admin-') as xas_tmp:
            xas_root = Path(xas_tmp)
            (xas_root / 'source.zip').write_bytes(xas_data)
            (xas_root / 'policy.json').write_text(json.dumps(xas_policy))
            try:
                # -I aísla el intérprete de la configuración de Python del
                # usuario. El punto de entrada agrega solo el bundle explícito.
                # stdout aporta el resultado JSON y stderr sirve para soporte.
                xas_process = subprocess.run([
                    xas_python, '-I', '-c', xas_runner, str(xas_bundle),
                    str(xas_root / 'source.zip'), str(xas_root / 'protected.zip'), str(xas_root / 'policy.json'),
                ], capture_output=True, text=True, timeout=120, cwd=xas_tmp, check=False, env=build_env)
            except (OSError, subprocess.TimeoutExpired):
                raise UserError(_('No se pudo generar la entrega en dos minutos. Revisa el ZIP o contacta a soporte.')) from None
            # Un error del generador se muestra como aviso en Odoo. Guarda
            # solo el final de stderr en el log para facilitar el diagnóstico.
            if xas_process.returncode:
                xas_logger.warning('AS Shield packaging failed: %s', xas_process.stderr[-2000:])
                raise UserError(_('No se pudo procesar el ZIP. Debe contener módulos completos y válidos para Odoo 17; no se admiten enlaces, rutas externas ni archivos cifrados. El técnico puede revisar el registro del servidor.'))
            xas_result = json.loads(xas_process.stdout)
            # ADMIN firma el inventario del código ya generado. La clave
            # privada queda en ADMIN y el ZIP solo contiene la firma pública.
            from ..xas_generator.as_shield.releases import sign_module_files
            package = xas_root / 'protected.zip'
            try:
                sign_module_files(package, xas_product,
                                  self.env['xas.as.shield.license.contract']._xas_signing_key())
            except (OSError, ValueError, zipfile.BadZipFile) as error:
                raise UserError(_('No se pudo firmar el inventario de integridad.')) from error
            xas_output = package.read_bytes()
        # Guarda el resultado en el registro temporal para habilitar la
        # descarga desde el formulario y una eventual publicación posterior.
        self.write({
            'xas_output': base64.b64encode(xas_output),
            'xas_output_filename': 'xas-modulos-protegidos-odoo17.zip',
            'xas_summary': 'Entrega Odoo 17 / Python 3.11. Dependencia obligatoria: xas_as_shield_license.\nMódulos: ' + ', '.join(xas_result['xas_modules']),
        })
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form', 'target': 'current'}

    def xas_action_publish(self):
        """Firma y publica la entrega vigente del proyecto en su carpeta SFTP."""
        self.ensure_one()
        self._xas_require_admin()
        if not self.xas_project_id or not self.xas_output:
            raise UserError(_('Selecciona un proyecto y genera el ZIP antes de publicar.'))
        # release_root apunta a la carpeta física ya compartida por SFTP.
        # Exige que la ruta sea absoluta y que la carpeta exista en el servidor.
        setting = self.env['ir.config_parameter'].sudo().get_param('xas_as_shield.release_root')
        root = Path(setting or '')
        if not root.is_absolute() or not root.is_dir():
            raise UserError(_('Configura xas_as_shield.release_root con una carpeta SFTP existente.'))
        from ..xas_generator.as_shield.releases import publish
        # Las publicaciones del mismo proyecto se ordenan antes de reemplazar el índice.
        self.env.cr.execute('SELECT id FROM xas_as_shield_project WHERE id=%s FOR UPDATE',
                            (self.xas_project_id.id,))
        try:
            # publish genera el nombre versionado y firma el índice con la
            # clave privada de ADMIN. El índice vigente se cambia después de
            # escribir el ZIP completo, para que el cliente lo encuentre listo.
            manifest = publish(root, self.xas_project_id.xas_code,
                               base64.b64decode(self.xas_output, validate=True),
                               self.env['xas.as.shield.license.contract']._xas_signing_key())
        except (ValueError, OSError, KeyError, zipfile.BadZipFile) as error:
            xas_logger.warning('No se pudo publicar una entrega AS Shield: %s', error)
            raise UserError(_('No se pudo publicar la entrega. Revisa el ZIP y los permisos de la carpeta.')) from error
        # Muestra el nombre versionado que quedó publicado para el proyecto.
        self.xas_published_filename = manifest['file']
