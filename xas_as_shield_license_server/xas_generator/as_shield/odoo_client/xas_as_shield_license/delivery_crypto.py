"""Cifrado de claves de entrega vinculado a la identidad y al permiso firmado."""

# El cliente deriva su clave de intercambio de la identidad local. Verifica
# el contexto autenticado al abrir las claves entregadas por ADMIN.
import os

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from .protocol import xas_b64, xas_canonical, xas_unb64


def xas_derive(secret, purpose):
    """Deriva 32 bytes mediante HKDF-SHA256 para el uso indicado."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=purpose).derive(secret)


def xas_module_key(master, product, module):
    # Una licencia parcial recibe solo las claves de los módulos permitidos.
    """Obtiene la clave de un módulo a partir de la clave maestra y el producto."""
    return xas_derive(master, xas_canonical(['xas-module-v2', product, module]))


def xas_exchange_key(identity):
    """Deriva la clave privada X25519 que abre las entregas de esta instalación."""
    raw = identity.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    secret = os.environ.get('XAS_SHIELD_INSTALLATION_SECRET')
    if secret is None:
        # Compatibilidad con permisos antiguos derivados únicamente de la identidad.
        derived = xas_derive(raw, b'xas-installation-exchange-v1')
    else:
        if len(secret) != 64 or any(ch not in '0123456789abcdefABCDEF' for ch in secret):
            raise ValueError('XAS_SHIELD_INSTALLATION_SECRET debe contener 32 bytes en hexadecimal')
        # HKDF-SHA256 combina la identidad privada y los 32 bytes del secreto.
        # La etiqueta separa esta derivación del esquema anterior.
        derived = xas_derive(raw + bytes.fromhex(secret), b'xas-installation-exchange-env-v1')
    return X25519PrivateKey.from_private_bytes(derived)


def xas_public_exchange(key):
    """Codifica la parte pública X25519 para enviarla en una solicitud."""
    return xas_b64(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def xas_seal(private, public, context, plaintext):
    """Cifra y autentica los datos para la clave pública de la instalación destinataria."""
    shared = private.exchange(X25519PublicKey.from_public_bytes(xas_unb64(public)))
    nonce = os.urandom(12)
    box = AESGCM(xas_derive(shared, b'xas-lease-keys-v1')).encrypt(nonce, plaintext, context)
    return {'public': xas_public_exchange(private), 'nonce': xas_b64(nonce), 'box': xas_b64(box)}


def xas_open(private, envelope, context):
    """Descifra y verifica los datos recibidos usando la clave privada y su contexto."""
    shared = private.exchange(X25519PublicKey.from_public_bytes(xas_unb64(envelope['public'])))
    return AESGCM(xas_derive(shared, b'xas-lease-keys-v1')).decrypt(
        xas_unb64(envelope['nonce']), xas_unb64(envelope['box']), context)
