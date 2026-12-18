"""Permisos Ed25519: verificación local, sin secretos de firma en el cliente."""

# La serialización canónica hace que emisor y verificador firmen los mismos bytes.
# Las comprobaciones de destinatario y tiempo limitan el uso de cada permiso.
import base64
import hashlib
import json
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

class XasLeaseError(ValueError):
    pass

def xas_canonical(xas_payload):
    """Serializa los datos de forma estable para que ambos lados firmen los mismos bytes."""
    return json.dumps(xas_payload, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')

def xas_b64(xas_data):
    """Codifica bytes en Base64 apto para URL."""
    return base64.urlsafe_b64encode(xas_data).decode('ascii').rstrip('=')

def xas_unb64(xas_value):
    """Recupera los bytes de un valor Base64 apto para URL."""
    # Limita la entrada antes de decodificar y repone el relleno que se omitió al enviarla.
    if not isinstance(xas_value, str) or len(xas_value) > 16384:
        raise XasLeaseError('Permiso inválido')
    try:
        return base64.b64decode(xas_value + '=' * (-len(xas_value) % 4), altchars=b'-_', validate=True)
    except (ValueError, TypeError) as exc:
        raise XasLeaseError('Permiso inválido') from exc

def xas_verify(xas_envelope, xas_public_key, xas_database_id, xas_product, xas_license_id, xas_nonce=None, xas_now=None, xas_installation_id=None):
    """Comprueba autenticidad y destinatario; nunca confía en la fecha del cliente para firmar."""
    try:
        # Comprueba la firma del administrador antes de interpretar los datos del permiso.
        xas_payload = xas_envelope['xas_payload']
        if not isinstance(xas_payload, dict):
            raise ValueError('Permiso inválido')
        Ed25519PublicKey.from_public_bytes(xas_unb64(xas_public_key)).verify(xas_unb64(xas_envelope['xas_signature']), xas_canonical(xas_payload))
    except (KeyError, TypeError, ValueError, InvalidSignature) as exc:
        raise XasLeaseError('No se pudo verificar la firma del servidor') from exc
    if xas_payload.get('xas_version') != (2 if xas_installation_id else 1) or any((xas_payload.get(xas_k) != xas_v for xas_k, xas_v in (('xas_database_id', xas_database_id), ('xas_product', xas_product), ('xas_license_id', xas_license_id)))):
        raise XasLeaseError('El permiso corresponde a otra base de datos o producto')
    # La base puede tener copias: también debe coincidir la identidad del servidor cliente.
    if xas_installation_id and xas_payload.get('xas_installation_id') != xas_installation_id:
        raise XasLeaseError('Este permiso pertenece a otra instalación. Solicita autorización en ADMIN.')
    if xas_nonce is not None and xas_payload.get('xas_nonce') != xas_nonce:
        raise XasLeaseError('La respuesta no corresponde a esta solicitud')
    if type(xas_payload.get('xas_allow')) is not bool or not isinstance(xas_payload.get('xas_modules'), list):
        raise XasLeaseError('Permiso mal formado')
    for xas_key in ('xas_issued_at', 'xas_expires_at', 'xas_refresh_after'):
        if type(xas_payload.get(xas_key)) is not int:
            raise XasLeaseError('Fechas de permiso inválidas')
    xas_now = int(time.time()) if xas_now is None else int(xas_now)
    if xas_payload['xas_issued_at'] > xas_now + 300 or xas_payload['xas_expires_at'] < xas_payload['xas_issued_at']:
        raise XasLeaseError('El reloj no coincide con el servidor de licencias')
    return xas_payload

def xas_authorize_cached(xas_envelope, xas_public_key, xas_database_id, xas_product, xas_license_id, xas_module, xas_now=None, xas_last_seen=0, xas_installation_id=None):
    """Verifica el permiso firmado y comprueba que habilite el módulo solicitado."""
    # Primero verifica la firma. Después considera el vencimiento y los módulos habilitados.
    xas_now = int(time.time()) if xas_now is None else int(xas_now)
    xas_payload = xas_verify(xas_envelope, xas_public_key, xas_database_id, xas_product, xas_license_id, xas_now=xas_now, xas_installation_id=xas_installation_id)
    if xas_now < int(xas_last_seen) - 300:
        raise XasLeaseError('El reloj retrocedió; se requiere una validación en línea')
    if not xas_payload['xas_allow']:
        raise XasLeaseError('La licencia no está autorizada. Contacta al administrador')
    if xas_now >= xas_payload['xas_expires_at']:
        raise XasLeaseError('Venció el plazo sin conexión. Conecta Internet y valida la licencia')
    if '*' not in xas_payload['xas_modules'] and xas_module not in xas_payload['xas_modules']:
        if xas_module == '*':
            raise XasLeaseError('La comprobación no identifica un módulo concreto para esta licencia.')
        raise XasLeaseError(f'El módulo {xas_module} no está incluido en la licencia.')
    return xas_payload


def xas_verify_installation(xas_data, xas_now=None):
    """La firma prueba posesión de la clave externa; IP y MAC no son credenciales."""
    try:
        xas_unsigned = dict(xas_data)
        xas_signature = xas_unsigned.pop('xas_installation_signature')
        if xas_unsigned.get('xas_version') != 2:
            raise ValueError('Actualiza el cliente AS Shield')
        for xas_field in ('xas_installation_id', 'xas_installation_key', 'xas_machine', 'xas_hostname', 'xas_mac'):
            if not isinstance(xas_unsigned.get(xas_field), str) or len(xas_unsigned[xas_field]) > 250:
                raise ValueError('Identidad inválida')
        # Reconstruye el identificador a partir de la clave pública y la huella del servidor.
        xas_expected = hashlib.sha256((xas_unsigned['xas_installation_key'] + ':' + xas_unsigned['xas_machine']).encode()).hexdigest()
        if xas_expected != xas_unsigned['xas_installation_id']:
            raise ValueError('Identidad inválida')
        xas_now = int(time.time()) if xas_now is None else xas_now
        if type(xas_unsigned.get('xas_request_at')) is not int or abs(xas_now - xas_unsigned['xas_request_at']) > 300:
            raise ValueError('Solicitud vencida')
        Ed25519PublicKey.from_public_bytes(xas_unb64(xas_unsigned['xas_installation_key'])).verify(xas_unb64(xas_signature), xas_canonical(xas_unsigned))
    except (KeyError, TypeError, InvalidSignature) as xas_error:
        raise ValueError('Firma de instalación inválida') from xas_error
    return xas_unsigned
