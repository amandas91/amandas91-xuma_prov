"""Respalda y desinstala únicamente los desarrollos protegidos del servicio Odoo seleccionado."""

# El asistente separa la preparación del respaldo, la autorización de envío
# y la confirmación de desinstalación. Cada acción comprueba su fase y permisos.
from contextlib import contextmanager
from datetime import timedelta
import base64
import json
import hashlib
import os
import requests
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import re
import time
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pathlib import Path
import tempfile

from odoo import SUPERUSER_ID, _, api, fields, models, sql_db
from odoo.http import db_filter
from odoo.modules.registry import Registry
from odoo.tools import config
from odoo.exceptions import AccessError, UserError
from odoo.service.db import check_super, list_dbs
from ..day_zero_backup import build_backup
from ..identity import _xas_identity_path, xas_identity
from ..protocol import xas_b64, xas_canonical, xas_unb64
from ..delivery_crypto import xas_seal
from .license import xas_catalog


class XasDayZero(models.TransientModel):
    _name = 'xas.shield.day.zero'
    _description = 'Regreso a Día 0'
    _transient_max_hours = 1

    stage = fields.Selection([('initial', 'Preparar'), ('ready', 'Autorizar'),
                              ('done', 'Finalizado')], default='initial', readonly=True)
    backup_only = fields.Boolean(readonly=True)
    recipient = fields.Char(readonly=True)
    upload_deadline = fields.Integer(readonly=True)
    uploaded = fields.Boolean(readonly=True)
    grant = fields.Char(readonly=True)
    product = fields.Char(readonly=True)
    inventory = fields.Json(readonly=True)
    module_names = fields.Text(readonly=True)
    backup = fields.Binary(attachment=True, readonly=True)

    def _check_operator(self):
        """Exige la sesión del administrador que abrió este asistente."""
        self.ensure_one()
        if not self.env.user.has_group('base.group_system') or self.create_uid != self.env.user:
            raise AccessError(_('Solo el administrador que inició Día 0 puede continuar.'))
        self.check_access_rule('read')

    @contextmanager
    def _database(self, name):
        """Usa el cursor de la petición para la base que inició el asistente."""
        if name == self.env.cr.dbname:
            yield self.env(user=SUPERUSER_ID)
        else:
            with Registry(name).cursor() as cursor:
                yield api.Environment(cursor, SUPERUSER_ID, {})

    def _installed_developments(self, env):
        """Identifica módulos protegidos y comprueba que la operación pueda continuar."""
        records = env['ir.module.module']
        modules = records.search([
            ('state', '=', 'installed'),
            ('dependencies_id.name', '=', 'xas_as_shield_license'),
        ], order='name')
        extra = modules.downstream_dependencies() - modules
        if extra:
            raise UserError(_('%s tiene dependientes externos: %s', env.cr.dbname,
                              ', '.join(extra.mapped('name'))))
        if records.search_count([('state', 'in', ['to install', 'to remove', 'to upgrade'])]):
            raise UserError(_('Hay operaciones de módulos pendientes en %s.', env.cr.dbname))
        return modules

    def _inventory(self):
        """Incluye las bases con el validador aunque no tengan desarrollos activos."""
        if '%' in (config['dbfilter'] or ''):
            raise UserError(_('Día 0 requiere un filtro de bases fijo para identificar todo el servicio.'))
        candidates = db_filter(list_dbs(force=True))
        inventory = {}
        for name in sorted(set(candidates) | {self.env.cr.dbname}):
            with sql_db.db_connect(name).cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.ir_module_module')")
                if not cursor.fetchone()[0]:
                    continue
                cursor.execute("SELECT latest_version FROM ir_module_module WHERE name = %s AND state = 'installed'",
                               ('xas_as_shield_license',))
                if not cursor.fetchone():
                    continue
            with self._database(name) as env:
                inventory[name] = {module.name: module.latest_version
                                   for module in self._installed_developments(env)}
        if not any(inventory.values()):
            raise UserError(_('El servicio no tiene desarrollos protegidos instalados.'))
        return inventory

    @api.model
    def _open_ticket(self, ticket, signature):
        """Un enlace firmado y de un solo uso identifica la instalación y la base."""
        self._require_admin()
        try:
            message = xas_unb64(ticket)
            payload = json.loads(message)
            policy = xas_catalog()[payload['product']]
            public = Ed25519PublicKey.from_public_bytes(xas_unb64(policy['xas_public_key']))
            public.verify(xas_unb64(signature), message)
            database = self.env.cr.dbname
            uuid = self.env['ir.config_parameter'].sudo().get_param('database.uuid')
            expected = hashlib.sha256((uuid + '\x00' + database).encode()).hexdigest()
            now = int(time.time())
            license = self.env['xas.as.shield.license.client'].search([
                ('xas_product', '=', payload['product']), ('xas_license_id', '=', payload['license_id'])], limit=1)
            nonce = payload['nonce']
            if (payload['operation'] != 'day-zero' or payload['database'] != database
                    or payload['database_id'] != expected or not license
                    or payload['installation_id'] != xas_identity()[1]['xas_installation_id']
                    or not now <= payload['expires'] <= now + 300
                    or not re.fullmatch(r'[0-9a-f]{32}', nonce)):
                raise ValueError('Autorización fuera de alcance.')
        except (ValueError, KeyError, TypeError, InvalidSignature) as error:
            raise AccessError(_('El enlace de Día 0 no es válido o venció.')) from error

        # Un índice fuera de PostgreSQL impide reutilizar el enlace aunque se
        # restaure una base. Las entradas caducas se limpian al emitir otras.
        path = _xas_identity_path().parent / 'day-zero-tickets'
        path.mkdir(mode=0o700, exist_ok=True)
        for used in path.iterdir():
            try:
                if used.stat().st_mtime < now - 600:
                    used.unlink(missing_ok=True)
            except FileNotFoundError:
                continue
        try:
            (path / nonce).touch(mode=0o600, exist_ok=False)
        except FileExistsError as error:
            raise AccessError(_('El enlace ya se usó. Vuelve a abrir Día 0 desde ADMIN.')) from error
        return self.sudo().create({'grant': nonce, 'product': payload['product']})

    @api.model
    def _require_admin(self):
        """Limita el acceso al asistente a administradores de Odoo."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Día 0 requiere acceso de administrador.'))

    def _delegation(self):
        """Resuelve la autorización local correspondiente al tipo de operación."""
        self.ensure_one()
        if not self.grant or self.create_date < fields.Datetime.now() - timedelta(hours=1):
            raise AccessError(_('Abre Día 0 desde la fila de la instalación en ADMIN.'))
        policy = xas_catalog().get(self.product, {})
        key = policy.get('xas_public_key')
        if not key:
            raise AccessError(_('La instalación ya no reconoce la firma de ADMIN.'))
        fingerprint = hashlib.sha256(key.encode()).hexdigest()
        prefix = 'backup-' if self.backup_only else 'day-zero-'
        return _xas_identity_path().parent / (prefix + fingerprint + '.enabled')

    def action_prepare(self):
        """Genera el respaldo o pide autorización inicial si todavía falta."""
        self._check_operator()
        if self._delegation().is_file():
            return self.action_backup()
        return {'type': 'ir.actions.client', 'tag': 'xas_shield_day_zero_authorize',
                'params': {'wizard': self.id, 'backupOnly': self.backup_only}}

    def action_revoke_delegation(self):
        """Retira la autorización local para esta clase de operación."""
        self._check_operator()
        self._delegation().unlink(missing_ok=True)
        return {'type': 'ir.actions.act_window_close'}

    def _dialog(self):
        """Devuelve la acción que abre este registro en un diálogo."""
        return {'type': 'ir.actions.act_window', 'name': _('Solicitud de respaldo') if self.backup_only else _('Día 0'),
                'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new'}

    def action_backup(self, password=None):
        """Prepara el ZIP y guarda el inventario para la siguiente confirmación."""
        self._check_operator()
        self.env.cr.execute('SELECT id FROM xas_shield_day_zero WHERE id = %s FOR UPDATE', (self.id,))
        self.invalidate_recordset(['stage'])
        delegation = self._delegation()
        if not delegation.is_file():
            # Solo la primera autorización requiere la contraseña del servicio.
            if not password or password == 'admin' or not check_super(password):
                raise AccessError(_('Se requiere la contraseña maestra para autorizar esta operación por primera vez.'))
            delegation.touch(mode=0o600, exist_ok=True)
        if self.stage != 'initial':
            raise UserError(_('El respaldo ya se generó.'))
        inventory = self._inventory()
        with tempfile.TemporaryDirectory(prefix='shield-dia0-') as directory:
            root = Path(directory)
            backup = root / 'paquete.zip'
            build_backup(inventory, root, backup)
            self.sudo().write({'backup': base64.b64encode(backup.read_bytes()),
                               'inventory': inventory,
                               'module_names': '\n'.join(
                                   f'{name}: {", ".join(modules) or _("solo respaldo")}'
                                   for name, modules in inventory.items()), 'stage': 'ready'})
        return self.action_download()

    def action_download(self):
        """Abre la descarga del ZIP previamente generado."""
        self._check_operator()
        if self.stage != 'ready':
            raise UserError(_('Primero genera los respaldos.'))
        return {'type': 'ir.actions.client', 'tag': 'xas_shield_day_zero_download',
                'params': {'wizard': self.id, 'dialog': self._dialog()}}

    def action_upload_backup(self):
        """Envía únicamente tras la confirmación en el asistente local."""
        self._check_operator()
        if (not self.backup_only or self.stage != 'ready' or self.uploaded
                or self.upload_deadline <= time.time() or not self._delegation().is_file()):
            raise AccessError(_('El respaldo no está autorizado para envío.'))
        policy = xas_catalog()[self.product]
        from ..guard import xas_verify_integrity
        xas_verify_integrity(self.env, policy)
        endpoint = policy['xas_server_url'].rstrip('/')
        if urlsplit(endpoint).scheme != 'https':
            raise UserError(_('El envío de respaldos requiere un servidor ADMIN HTTPS.'))
        license = self.env['xas.as.shield.license.client'].search([
            ('xas_product', '=', self.product)], limit=1)
        database = self.env.cr.dbname
        uuid = self.env['ir.config_parameter'].sudo().get_param('database.uuid')
        database_id = hashlib.sha256((uuid + '\x00' + database).encode()).hexdigest()
        identity, public = xas_identity()
        payload = base64.b64decode(self.with_context(bin_size=False).backup)
        if not payload or len(payload) > 32 * 1024 * 1024:
            raise UserError(_('El respaldo excede el límite de envío de 32 MiB. Puedes descargarlo localmente.'))
        context = xas_canonical(['day-zero-backup-v1', self.grant,
                                 public['xas_installation_id'], database_id])
        key, nonce = AESGCM.generate_key(bit_length=256), os.urandom(12)
        ciphertext = AESGCM(key).encrypt(nonce, payload, context)
        data = dict(public, xas_version=2, xas_request_at=int(time.time()), request=self.grant,
                    database_id=database_id, license_id=license.xas_license_id, nonce=xas_b64(nonce),
                    sha256=hashlib.sha256(ciphertext).hexdigest(),
                    box=xas_seal(X25519PrivateKey.generate(), self.recipient, context, key))
        data['xas_installation_signature'] = xas_b64(identity.sign(xas_canonical(data)))
        try:
            with requests.post(endpoint + '/xas-as-shield/v1/day-zero-backup', data=ciphertext,
                               headers={'X-AS-Shield-Backup': xas_b64(xas_canonical(data)),
                                        'Content-Type': 'application/octet-stream'},
                               timeout=(5, 120), allow_redirects=False) as response:
                if response.status_code != 204:
                    raise UserError(_('ADMIN no confirmó la recepción (HTTP %s).', response.status_code))
        except requests.RequestException as error:
            raise UserError(_('No se pudo enviar el respaldo a ADMIN.')) from error
        self.sudo().write({'uploaded': True})
        return self._dialog()

    def action_apply(self):
        """Revalida el inventario y desinstala los módulos tras la confirmación local."""
        self._check_operator()
        if self.backup_only:
            raise AccessError(_('Esta solicitud solo prepara el respaldo.'))
        self.env.cr.execute('SELECT id FROM xas_shield_day_zero WHERE id = %s FOR UPDATE', (self.id,))
        self.invalidate_recordset(['stage', 'inventory', 'backup'])
        if self.stage != 'ready' or not self.with_context(bin_size=True).backup:
            raise UserError(_('Genera los respaldos antes de autorizar Día 0.'))
        if not self._delegation().is_file():
            raise AccessError(_('Se retiró la autorización de Día 0 para esta instalación.'))
        inventory = self._inventory()
        if inventory != self.inventory:
            raise UserError(_('Cambió el inventario de bases o módulos. Genera respaldos nuevos.'))
        self.sudo().write({'stage': 'done'})
        # Cada Odoo ejecuta su propia transacción de desinstalación. Guarda la
        # autorización antes de empezar y bloquea la reutilización del asistente.
        self.env.cr.commit()
        current = self.env.cr.dbname
        completed = []
        for name in sorted(inventory, key=lambda name: (name == current, name)):
            if not inventory[name]:
                continue
            try:
                with self._database(name) as env:
                    modules = self._installed_developments(env)
                    if {module.name: module.latest_version for module in modules} != inventory[name]:
                        raise UserError(_('Cambió el inventario de %s.', name))
                    modules.button_immediate_uninstall()
                completed.append(name)
            except Exception:
                import logging
                logging.getLogger(__name__).exception('Falló Día 0 en %s', name)
                raise UserError(_('Día 0 se detuvo en %s. Bases completadas: %s. Conserva el respaldo y revisa el registro de Odoo.',
                                  name, ', '.join(completed) or _('ninguna'))) from None
        return {'type': 'ir.actions.client', 'tag': 'reload'}
