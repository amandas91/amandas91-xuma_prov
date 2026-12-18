"""Cuentas hijas SW con identidad durable y credenciales sólo centrales."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
import requests

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from .inventory import central_only


@contextmanager
def account_lock(env, identity):
    # El bloqueo de sesión permanece durante los commits previos a SW.
    # Evita dos altas/abonos simultáneos de la misma cuenta.
    env.cr.execute('SELECT pg_try_advisory_lock(hashtext(%s))', ('sw-child:' + identity,))
    if not env.cr.fetchone()[0]:
        raise UserError('Esta cuenta SW tiene otra operación en curso. Intenta de nuevo al terminar.')
    try:
        yield
    finally:
        # Una excepción SQL deja el cursor abortado hasta el rollback.
        try:
            env.cr.execute('SELECT pg_advisory_unlock(hashtext(%s))', ('sw-child:' + identity,))
        except Exception:
            env.cr.rollback()
            env.cr.execute('SELECT pg_advisory_unlock(hashtext(%s))', ('sw-child:' + identity,))


class ChildAccount(models.Model):
    _name = 'xas.sw.child.account'
    _inherit = 'xas.sw.protected'
    _description = 'Cuenta hija real de SW'
    _rec_name = 'xas_email'

    xas_wallet_id = fields.Many2one('xas.sw.wallet', required=True, ondelete='restrict', string='Base y RFC')
    xas_environment = fields.Selection(related='xas_wallet_id.xas_environment', store=True)
    xas_rfc = fields.Char(related='xas_wallet_id.xas_rfc', store=True)
    xas_email = fields.Char(required=True, string='Usuario SW', copy=False)
    xas_name = fields.Char(required=True, string='Nombre fiscal')
    xas_user_id = fields.Char(string='ID de cuenta hija SW', copy=False)
    xas_state = fields.Selection([('prepared', 'Alta pendiente'), ('ready', 'Registrada')], default='prepared', required=True, string='Estado')
    xas_password_cipher = fields.Char(groups='base.group_system', copy=False, exportable=False)
    xas_token_cipher = fields.Char(groups='base.group_system', copy=False, exportable=False)
    xas_token_until = fields.Datetime(groups='base.group_system', copy=False)
    xas_funding_pending = fields.Boolean(string='Abono pendiente de confirmar', copy=False)
    xas_funding_reference = fields.Char(string='Referencia del último abono', copy=False)
    _wallet_unique = models.Constraint('UNIQUE(xas_wallet_id)', 'Esta base y RFC ya tienen una cuenta hija en este ambiente.')
    _email_unique = models.Constraint('UNIQUE(xas_email, xas_environment)', 'Este usuario SW ya está asociado a otra cuenta.')
    _remote_unique = models.Constraint('UNIQUE(xas_user_id, xas_environment)', 'Esta cuenta SW ya está asociada a otro saldo.')

    def _cipher(self):
        central_only(self.env)
        params = self.env['ir.config_parameter'].sudo()
        # El bloqueo global de inventario serializa la primera creación.
        key = params.get_param('xas_sw_cfdi.child_encryption_key')
        if not key:
            key = Fernet.generate_key().decode()
            params.set_param('xas_sw_cfdi.child_encryption_key', key)
        try:
            return Fernet(key.encode())
        except (ValueError, TypeError):
            raise UserError('La clave central de cifrado SW no es válida. No la reemplaces si existen cuentas registradas.') from None

    def _encrypt(self, value):
        return self._cipher().encrypt(value.encode()).decode()

    def _decrypt(self, value):
        try:
            return self._cipher().decrypt((value or '').encode()).decode()
        except (InvalidToken, ValueError):
            raise UserError('No se pueden descifrar las credenciales de la cuenta hija. Recupera la clave central del respaldo.') from None

    def _request(self, method, path, *, payload=None, params=None, authenticate=False):
        central_only(self.env)
        environment = self.xas_environment
        if environment not in ('test', 'production'):
            raise UserError('El ambiente de la cuenta hija no es válido.')
        suffix = '.test' if environment == 'test' else ''
        host = 'https://services%s.sw.com.mx' % suffix if authenticate else 'https://api%s.sw.com.mx' % suffix
        headers = {}
        if not authenticate:
            token = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.%s.token' % environment)
            if not token:
                raise UserError('Configura el token de distribuidor SW del ambiente correspondiente.')
            headers['Authorization'] = 'Bearer ' + token
        try:
            response = requests.request(method, host + path, headers=headers, json=payload,
                params=params, timeout=(5, 30), allow_redirects=False)
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict) or body.get('status') != 'success':
                raise ValueError()
            return body
        except (requests.RequestException, ValueError, TypeError):
            # Nunca propagar respuestas que contengan contraseñas o tokens.
            raise UserError('SW no confirmó la operación de la cuenta hija. Verifica token de distribuidor, permisos y conexión. No se usará la cuenta padre para timbrar.') from None

    def _verify_remote(self, data):
        self.ensure_one()
        if (not isinstance(data, dict) or data.get('taxId') != self.xas_rfc
                or (data.get('email') or '').casefold() != self.xas_email.casefold()
                or data.get('isActive') is not True or data.get('profile') != 3
                or data.get('isAdmin') is True):
            raise UserError('La identidad o el estado de la cuenta hija SW no coincide con esta base y RFC.')
        try:
            identifier = str(UUID(data['idUser']))
        except (ValueError, KeyError, TypeError, AttributeError):
            raise UserError('SW no devolvió un ID válido de cuenta hija.') from None
        if self.xas_user_id and self.xas_user_id != identifier:
            raise UserError('El ID remoto difiere del guardado. Administración debe revisar la cuenta hija.')
        return identifier

    @api.model
    def _ensure(self, wallet, name, email):
        central_only(self.env)
        identity = '%s:%s:%s' % (wallet.xas_database, wallet.xas_rfc, wallet.xas_environment)
        with account_lock(self.env, identity):
            self.env['xas.sw.stock']._locked(wallet.xas_environment)
            child = self.search([('xas_wallet_id', '=', wallet.id)], limit=1)
            if not child:
                # El usuario deriva del correo con el que se registró la base.
                # El alias estable mantiene separados RFC y ambientes.
                mailbox = (email or '').strip().lower()
                if mailbox.count('@') != 1 or any(c.isspace() for c in mailbox):
                    raise UserError('La base necesita un correo de registro válido para crear su cuenta SW (con soporte de alias +).')
                local, domain = mailbox.split('@')
                if not local or not domain or not name:
                    raise UserError('Se requiere nombre fiscal y un correo de registro válido.')
                alias = hashlib.sha256(identity.encode()).hexdigest()[:24]
                login = '%s+%s@%s' % (local, alias, domain)
                if len(login.split('@')[0]) > 64:
                    raise UserError('El buzón SW es demasiado largo para generar sus alias de cuenta hija.')
                password = 'Aa1!' + secrets.token_urlsafe(16)
                child = self._create_internal({'xas_wallet_id': wallet.id, 'xas_name': name,
                    'xas_email': login, 'xas_password_cipher': self._encrypt(password)})
                # El identificador y la contraseña sobreviven a una respuesta
                # perdida. Nunca se cambia la contraseña de una cuenta ajena.
                self.env.cr.commit()
            found = child._request('GET', '/management/v2/api/dealers/users',
                params={'Email': child.xas_email, 'TaxId': wallet.xas_rfc, 'Page': 1, 'PerPage': 50})
            users = found.get('data')
            meta = found.get('meta') or {}
            if not isinstance(users, list) or len(users) > 1 or meta.get('totalCount', len(users)) != len(users):
                raise UserError('La búsqueda SW no identifica una única cuenta hija. Revisa los usuarios del distribuidor.')
            if users:
                identifier = child._verify_remote(users[0])
            elif child.xas_user_id:
                raise UserError('La cuenta hija guardada ya no pertenece al distribuidor configurado. No se creará otra.')
            else:
                # SW limita la contraseña a 30 caracteres. Migrar sólo un
                # intento pendiente cuya búsqueda confirma que aún no existe.
                if len(child._decrypt(child.xas_password_cipher)) > 30:
                    child._write_internal({'xas_password_cipher': child._encrypt('Aa1!' + secrets.token_urlsafe(16))})
                    self.env.cr.commit()
                data = child._request('POST', '/management/v2/api/dealers/users', payload={
                    'name': child.xas_name, 'taxId': wallet.xas_rfc, 'email': child.xas_email,
                    'password': child._decrypt(child.xas_password_cipher), 'stamps': 0,
                    'isUnlimited': False,
                    **({'notificationEmail': email} if email and '@' in email else {}),
                }).get('data')
                identifier = child._verify_remote(data)
            child._write_internal({'xas_user_id': identifier, 'xas_state': 'ready'})
            self.env.cr.commit()
            return child

    def _service(self):
        self.ensure_one()
        if self.xas_state != 'ready' or not self.xas_user_id:
            raise UserError('Primero completa el alta de la cuenta hija SW.')
        if not self.xas_token_cipher or not self.xas_token_until or self.xas_token_until <= fields.Datetime.now() + timedelta(minutes=2):
            data = self._request('POST', '/v2/security/authenticate', authenticate=True,
                payload={'user': self.xas_email, 'password': self._decrypt(self.xas_password_cipher)}).get('data')
            try:
                token = data['token']
                expiry = datetime.fromtimestamp(data['expires_in'], timezone.utc).replace(tzinfo=None)
                if not isinstance(token, str) or not token or expiry <= fields.Datetime.now() + timedelta(minutes=2):
                    raise ValueError()
            except (ValueError, KeyError, TypeError, OverflowError, OSError):
                raise UserError('SW no devolvió un token vigente de la cuenta hija.') from None
            self._write_internal({'xas_token_cipher': self._encrypt(token), 'xas_token_until': expiry})
        return self.env['l10n_mx_cfdi.cfdi_service'].new({'name': 'Cuenta hija SW', 'provider': 'swsapien',
            'sandbox_mode': self.xas_environment == 'test', 'pac_token': self._decrypt(self.xas_token_cipher)})

    def _ensure_stamp_balance(self):
        self.ensure_one()
        stock = self.env['xas.sw.stock']._locked(self.xas_environment)
        self.xas_wallet_id.invalidate_recordset()
        if self.xas_wallet_id.xas_blocked or self.xas_wallet_id.xas_balance < 1 or stock.xas_available < 1:
            raise UserError('No hay saldo local disponible para financiar el timbrado de esta cuenta hija.')
        orders = self.env['xas.sw.order']
        if orders.search_count([('xas_wallet_id','=',self.xas_wallet_id.id),
                ('xas_sw_delivery_state','in',['pending','sending','uncertain'])]):
            raise UserError('Tu compra está pendiente de habilitarse o conciliarse. No se enviará otro abono mientras tanto.')
        data = self._request('GET', '/management/v2/api/dealers/balance/users/' + self.xas_user_id).get('data')
        if not isinstance(data, dict) or data.get('idUser') != self.xas_user_id or data.get('isUnlimited') is not False:
            raise UserError('El saldo remoto no corresponde a una cuenta hija limitada.')
        balance = data.get('stampsBalance')
        if isinstance(balance, bool) or not isinstance(balance, int) or balance < 0:
            raise UserError('SW no devolvió un saldo válido para la cuenta hija.')
        if balance > 0:
            self._write_internal({'xas_funding_pending': False})
            return
        delivered = orders._read_group([('xas_wallet_id','=',self.xas_wallet_id.id),
            ('xas_sw_delivery_state','=','done')],[],['xas_quantity:sum'])[0][0] or 0
        if self.xas_wallet_id.xas_net_credited <= delivered:
            raise UserError('El saldo remoto no coincide con las bolsas entregadas. Solicita conciliación; no se abonarán timbres adicionales.')
        if self.xas_funding_pending:
            raise UserError('Un abono anterior no está confirmado en SW. Revisa la cuenta hija antes de reintentar; no se enviará otro abono.')
        # Transferencia mínima bajo demanda, respaldada por saldo local.
        # SW no documenta idempotencia en abonos: se marca antes de enviar.
        reference = 'TUERP-%s' % uuid4()
        self._write_internal({'xas_funding_pending': True, 'xas_funding_reference': reference})
        self.env.cr.commit()
        body = self._request('POST', '/management/v2/api/dealers/users/' + self.xas_user_id + '/stamps',
            payload={'stamps': 1, 'comment': reference})
        if isinstance(body.get('data'), bool) or not isinstance(body.get('data'), int) or body['data'] < 1:
            raise UserError('No se confirmó el abono a la cuenta hija. Revisa el saldo en SW antes de reintentar.')
        self._write_internal({'xas_funding_pending': False})
        self.env.cr.commit()

    def action_confirm_no_funding(self):
        central_only(self.env)
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo administración puede confirmar la revisión del abono SW.')
        for child in self:
            with account_lock(self.env, '%s:%s:%s' % (child.xas_wallet_id.xas_database, child.xas_rfc, child.xas_environment)):
                child._write_internal({'xas_funding_pending': False})
        return True
