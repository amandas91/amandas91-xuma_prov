"""Puntos de entrada usados por el generador: independientes de Git y GitHub."""

# Las llamadas insertadas por el generador llegan aquí antes de ejecutar lógica
# protegida. El control usa la política y la base de la operación.
import logging
import time
from odoo.exceptions import UserError
from .identity import xas_identity

_logger = logging.getLogger(__name__)
_INTEGRITY_MESSAGE = 'El software fue alterado. Por favor contacta al correo soporte@analitica.space.'


def xas_loader_setup(env):
    """Permite preparar datos únicamente durante la carga interna de Odoo.

    Ambas condiciones deben cumplirse: el registro se está inicializando y aún
    no está listo para atender usuarios. No se usa ``install_mode`` ni ninguna
    bandera de contexto: un cliente RPC podría enviarlas y evadir la licencia.
    """
    # Consulta la fase de carga del registro antes de permitir la preparación interna.
    return bool(env and getattr(env.registry, '_init', False) and not getattr(env.registry, 'ready', True))


def xas_verify_integrity(env, policy, module=None):
    """Comprueba el código local antes de la instalación o de contactar a ADMIN."""
    from pathlib import Path
    from odoo.modules.module import get_module_path
    from .models.license import xas_catalog
    from .releases import INTEGRITY_FILE, RUNTIME, verify_module_files

    catalogue = xas_catalog().get(policy['xas_product'], {})
    required = set(catalogue.get('xas_integrity_modules', []))
    modules = required | {RUNTIME}
    strict = bool(policy.get('xas_integrity_required') or catalogue.get('xas_integrity_required'))
    if module and module != '*':
        modules.add(module)
    if not module:
        # Una revisión de red incluye todos los desarrollos instalados que
        # dependen del validador, incluso si llegaron en otra entrega.
        env.cr.execute(
            "SELECT m.name FROM ir_module_module m JOIN ir_module_module_dependency d "
            "ON d.module_id=m.id WHERE d.name=%s AND m.state='installed'", (RUNTIME,))
        modules.update(name for name, in env.cr.fetchall())
    for name in sorted(modules):
        location = get_module_path(name, display_warning=False)
        if not location:
            if name == module and strict:
                _logger.warning('No se encontró el módulo protegido %s.', name)
                raise UserError(_INTEGRITY_MESSAGE)
            continue
        folder = Path(location)
        if not (folder / INTEGRITY_FILE).exists() and not (
                strict and (name == module or name == RUNTIME or name in required)):
            continue
        try:
            verify_module_files(folder, policy['xas_product'], name, policy['xas_public_key'])
        except ValueError as error:
            # Conserva el detalle para soporte sin exponerlo en el aviso ni en el error RPC.
            _logger.warning('Falló la verificación de integridad: %s', error)
            raise UserError(_INTEGRITY_MESSAGE) from None


def xas_ensure_authorized(env, xas_policy, xas_module, xas_install=False):
    """Exige licencia para el uso; permite solo la preparación del registro.

    El pre_init y los métodos instrumentados pueden ejecutarse al cargar XML o
    crear estructuras. Esos pasos deben terminar para mostrar la activación.
    Fuera del cargador interno, incluso un administrador necesita autorización.
    """
    if xas_install:
        # Se ejecuta antes de permitir la preparación del registro de Odoo.
        xas_verify_integrity(env, xas_policy, xas_module)
    if xas_loader_setup(env):
        return

    if not env or 'xas.as.shield.license.client' not in env:
        raise UserError('Instala y configura AS Shield · Licencia de esta base antes de continuar.')
    # La caché dura solo en este cursor y se liga a la identidad de instalación;
    # una copia del respaldo no debe heredar permisos del servidor original.
    xas_cache = getattr(env.cr, '_xas_as_shield_permits', {})
    try:
        xas_installation = xas_identity()[1]['xas_installation_id']
    except (OSError, ValueError, KeyError) as xas_error:
        raise UserError('No se pudo verificar la identidad externa AS Shield.') from xas_error
    xas_key = (xas_policy['xas_product'], xas_module, xas_installation)
    xas_cached = xas_cache.get(xas_key)
    xas_now = int(time.time())
    if not xas_install and xas_cached and (xas_cached['xas_checked_at'] <= xas_now < min(xas_cached['xas_expires_at'], xas_cached['xas_check_after'])):
        return
    xas_grant = env['xas.as.shield.license.client'].sudo()._xas_ensure(xas_policy, xas_module, xas_force_online=xas_install)
    xas_cache[xas_key] = {'xas_checked_at': xas_now, 'xas_expires_at': xas_grant['xas_expires_at'], 'xas_check_after': min(xas_grant['xas_refresh_after'], xas_now + 60)}
    env.cr._xas_as_shield_permits = xas_cache

def xas_ensure_request(xas_policy, xas_module):
    """Toma la base de la petición web y verifica el permiso del módulo del controlador."""
    from odoo.http import request
    xas_ensure_authorized(request.env, xas_policy, xas_module)
