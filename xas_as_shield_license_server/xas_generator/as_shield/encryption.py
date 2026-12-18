"""Cifra únicamente la lógica que el módulo separó del registro de Odoo."""

# La lógica privada declarada por el addon se cifra para su carga bajo licencia.
# Los archivos necesarios para reconocer e instalar el addon siguen su propio flujo.
import ast
import hashlib
import marshal
import os
import re
import sys


PRIVATE_LOGIC = '_xas_private.py'


def key_variable(product):
    """Deriva un nombre de entorno distinto para cada producto de licencia."""
    return 'XAS_SHIELD_KEY_' + hashlib.sha256(product.encode()).hexdigest()[:24].upper()


def encrypt_private(source, module, policy):
    """Genera un puente público y un bloque autenticado sin incluir la clave."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    import json

    # Durante el empaquetado se usa la clave maestra del producto que configura ADMIN.
    variable = key_variable(policy['xas_product'])
    value = os.environ.get(variable, '')
    if not re.fullmatch(r'[0-9a-fA-F]{64}', value):
        raise ValueError(f'Configura {variable} con una clave hexadecimal de 32 bytes.')
    if sys.implementation.name != 'cpython':
        raise ValueError('La lógica cifrada requiere CPython.')
    filename = f'{module}/{PRIVATE_LOGIC}'
    tree = ast.parse(source, filename)
    if not any(isinstance(node, ast.FunctionDef) and node.name == 'xas_run' for node in tree.body):
        raise ValueError(f'{filename} debe declarar una función xas_run.')
    code = compile(tree, filename, 'exec', dont_inherit=True)
    cache_tag = sys.implementation.cache_tag
    # AES-GCM exige un nonce nuevo para cada bloque, incluso al reutilizar la clave.
    # El bloque se cifra al generar el ZIP. El secreto de instalación interviene después, en el cliente.
    nonce = os.urandom(12)
    # El formato canónico coincide con el derivador del administrador.
    purpose = json.dumps(['xas-module-v2', policy['xas_product'], module],
                         separators=(',', ':'), ensure_ascii=True).encode('ascii')
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=purpose).derive(bytes.fromhex(value))
    # Vincula el bloque al producto, al módulo y a la versión de CPython.
    aad = f'as-shield:v2:{policy["xas_product"]}:{module}:{cache_tag}'.encode()
    encrypted = AESGCM(key).encrypt(nonce, marshal.dumps(code), aad)
    wrapper = f"""from odoo.addons.xas_as_shield_license.private_logic import xas_execute_automatic

def xas_run(env, *args, **kwargs):
    return xas_execute_automatic(env, {policy!r}, {module!r}, {cache_tag!r},
                       {nonce!r}, {encrypted!r}, *args, **kwargs)
"""
    return wrapper.encode(), variable
