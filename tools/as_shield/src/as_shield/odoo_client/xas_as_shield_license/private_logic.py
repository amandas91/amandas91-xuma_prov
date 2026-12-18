"""Abre la lógica protegida justo antes de ejecutar una operación autorizada."""

# La lógica cifrada se abre al ejecutar una operación autorizada. La clave
# y el contexto de licencia determinan qué código se puede cargar.
import marshal
import os
import re
import sys

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from odoo.exceptions import UserError

from .delivery_crypto import xas_exchange_key, xas_open
from .identity import xas_identity
from .protocol import xas_canonical
from .guard import xas_ensure_authorized, xas_loader_setup


def xas_execute(env, policy, module, variable, cache_tag, nonce, encrypted, *args, **kwargs):
    # El permiso de preparar el registro no concede acceso a la lógica cifrada.
    """Descifra y ejecuta un módulo del formato anterior con la clave de entrega del entorno."""
    if xas_loader_setup(env):
        raise UserError('Esta operación requiere una instalación autorizada y lista.')
    xas_ensure_authorized(env, policy, module)
    if (sys.implementation.name, sys.implementation.cache_tag) != ('cpython', cache_tag):
        raise UserError('El paquete requiere otra versión de CPython. Contacta a soporte.')

    value = os.environ.get(variable, '')
    if not re.fullmatch(r'[0-9a-fA-F]{64}', value):
        raise UserError('Falta configurar la clave de esta entrega en el servicio de Odoo.')
    return _xas_run(env, bytes.fromhex(value), 'v1', policy, module, cache_tag, nonce, encrypted, args, kwargs)


def xas_execute_automatic(env, policy, module, cache_tag, nonce, encrypted, *args, **kwargs):
    """Pide un permiso de entrega y usa su clave para ejecutar la función cifrada."""
    if xas_loader_setup(env):
        raise UserError('Esta operación requiere una instalación autorizada y lista.')
    # Se comprueba el permiso general antes de consultar el permiso de descifrado.
    xas_ensure_authorized(env, policy, module)
    grant = env['xas.as.shield.license.client'].sudo()._xas_ensure(policy, module, xas_delivery=True)
    try:
        identity, _identity_data = xas_identity()
        # Abre la clave del módulo con la identidad y el secreto de esta instalación.
        envelope = grant['xas_delivery_key']
        context = xas_canonical([grant['xas_product'], module, grant['xas_installation_id'], grant['xas_nonce']])
        key = xas_open(xas_exchange_key(identity), envelope, context)
    except (InvalidTag, KeyError, ValueError, OSError, TypeError) as error:
        raise UserError('La clave de esta entrega no está disponible. Conecta Odoo y valida la licencia.') from error
    return _xas_run(env, key, 'v2', policy, module, cache_tag, nonce, encrypted, args, kwargs)


def _xas_run(env, key, version, policy, module, cache_tag, nonce, encrypted, args, kwargs):
    """Comprueba CPython, autentica el bloque cifrado y ejecuta la función en memoria."""
    if (sys.implementation.name, sys.implementation.cache_tag) != ('cpython', cache_tag):
        raise UserError('El paquete requiere otra versión de CPython. Contacta a soporte.')
    aad = f'as-shield:{version}:{policy["xas_product"]}:{module}:{cache_tag}'.encode()
    try:
        code = AESGCM(key).decrypt(nonce, encrypted, aad)
    except InvalidTag:
        raise UserError('La clave no coincide con la entrega o el paquete está dañado.') from None

    # La lógica se materializa en memoria después de autenticar el bloque completo.
    namespace = {'__name__': f'odoo.addons.{module}._xas_private',
                 '__package__': f'odoo.addons.{module}'}
    exec(marshal.loads(code), namespace)
    return namespace['xas_run'](env, *args, **kwargs)
