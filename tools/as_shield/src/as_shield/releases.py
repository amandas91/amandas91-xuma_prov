"""Publica ZIP protegidos y verifica su manifiesto firmado en el cliente."""

# ADMIN publica el ZIP y su índice firmado. El cliente consulta el índice vigente
# para reconocer el archivo, su tamaño y la huella que debe verificar.
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import uuid
import zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

MAX_ZIP = 300 * 1024 * 1024
MAX_EXTRACTED = 300 * 1024 * 1024
RUNTIME = 'xas_as_shield_license'
PRODUCT = re.compile(r'[a-z0-9][a-z0-9_-]{0,79}')
MODULE = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,127}')
VERSION = re.compile(r'\d{8}_\d{6}_\d{6}_[0-9a-f]{8}')


def canonical(value):
    """Devuelve los mismos bytes al firmar en ADMIN y verificar en el cliente."""
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


def decode(value):
    """Decodifica una clave pública o firma en Base64 apto para URL."""
    return base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)


def inspect_zip(archive, product):
    """Comprueba las rutas del ZIP y devuelve los módulos entregados para este producto."""
    if not PRODUCT.fullmatch(product):
        raise ValueError('Código de proyecto inválido.')
    entries = archive.infolist()
    if len(entries) > 10000 or sum(entry.file_size for entry in entries) > MAX_EXTRACTED:
        raise ValueError('El ZIP supera los límites de extracción.')
    names = set()
    roots = set()
    for entry in entries:
        name = entry.filename.rstrip('/')
        path = PurePosixPath(name)
        if (not name or path.as_posix() != name or path.is_absolute() or '..' in path.parts
                or '\\' in name or ':' in name or not MODULE.fullmatch(path.parts[0])
                or entry.flag_bits & 1
                or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)
                or (len(path.parts) == 1 and not entry.is_dir())
                or name.casefold() in names):
            raise ValueError('El ZIP contiene una ruta o entrada no permitida.')
        names.add(name.casefold())
        roots.add(path.parts[0])
    if RUNTIME not in roots or len(roots) < 2:
        raise ValueError('Se requiere el validador y al menos un módulo protegido.')
    for module in roots:
        archive.getinfo(f'{module}/__manifest__.py')
    catalog = archive.getinfo(f'{RUNTIME}/xas_catalog.json')
    if catalog.file_size > 65536 or set(json.loads(archive.read(catalog))) != {product}:
        raise ValueError('El ZIP no corresponde al proyecto elegido.')
    return sorted(roots - {RUNTIME})


def publish(root, product, payload, signing_key):
    """Guarda una versión inmutable y anuncia su disponibilidad solo al completar el ZIP."""
    if len(payload) > MAX_ZIP:
        raise ValueError('El ZIP supera el límite de publicación.')
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        modules = inspect_zip(archive, product)
        # Copia las firmas de los inventarios al índice para compararlas
        # visualmente con las que están dentro del ZIP.
        signatures = {}
        policy = json.loads(archive.read(f'{RUNTIME}/xas_catalog.json'))[product]
        entries = set(archive.namelist())
        for module in [RUNTIME, *modules]:
            filename = f'{module}/{INTEGRITY_FILE}'
            if policy.get('xas_integrity_required') and filename not in entries:
                raise ValueError(f'Falta el inventario firmado de {module}.')
            if filename in entries:
                with archive.open(filename) as stream:
                    encoded = stream.read(4 * 1024 * 1024 + 1)
                if len(encoded) > 4 * 1024 * 1024:
                    raise ValueError('Inventario de integridad demasiado grande.')
                envelope = json.loads(encoded)
                signature = envelope['signature']
                inventory = envelope['integrity']
                if inventory['product'] != product or inventory['module'] != module:
                    raise ValueError(f'El inventario firmado no corresponde a {module}.')
                public = signing_key.public_key()
                try:
                    public.verify(decode(signature), canonical(inventory))
                except InvalidSignature as error:
                    raise ValueError(f'Firma de integridad alterada en {module}.') from error
                signatures[module] = signature
    directory = Path(root) / product
    directory.mkdir(mode=0o750, exist_ok=True)
    version = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f') + '_' + uuid.uuid4().hex[:8]
    name = f'{product}_{version}.zip'
    manifest = dict(schema=1, product=product, version=version, file=name,
                    sha256=hashlib.sha256(payload).hexdigest(),
                    md5=hashlib.md5(payload, usedforsecurity=False).hexdigest(), size=len(payload),
                    odoo=17, python='3.11', modules=modules)
    if signatures:
        manifest['module_signatures'] = signatures
    envelope = dict(manifest=manifest, signature=base64.urlsafe_b64encode(
        signing_key.sign(canonical(manifest))).decode().rstrip('='))
    # Primero se completa el ZIP. Una lectura concurrente siempre ve un índice completo.
    with tempfile.TemporaryDirectory(prefix='.publicar-', dir=directory) as stage:
        staged = Path(stage)
        package = staged / name
        package.write_bytes(payload)
        package.chmod(0o640)
        package.replace(directory / name)
        index = staged / 'latest.json'
        index.write_bytes(canonical(envelope))
        index.chmod(0o640)
        # Conserva el índice de cada versión para comprobar una recuperación en QA.
        archived_index = staged / f'{version}.json'
        archived_index.write_bytes(index.read_bytes())
        archived_index.chmod(0o640)
        archived_index.replace(directory / archived_index.name)
        index.replace(directory / 'latest.json')
    return manifest


def verify_manifest(document, project, public_key):
    """Autentica el índice y acota qué archivo podrá descargar esta instalación."""
    try:
        envelope = json.loads(document)
        manifest = envelope['manifest']
        Ed25519PublicKey.from_public_bytes(decode(public_key)).verify(
            decode(envelope['signature']), canonical(manifest))
        version = manifest['version']
        modules = manifest['modules']
        if (manifest['schema'] != 1 or manifest['product'] != project or not PRODUCT.fullmatch(project)
                or not VERSION.fullmatch(version) or manifest['file'] != f'{project}_{version}.zip'
                or not isinstance(modules, list) or not modules or len(modules) > 100
                or any(not isinstance(name, str) or not MODULE.fullmatch(name) or name == RUNTIME
                       for name in modules) or modules != sorted(set(modules))
                or manifest['odoo'] != 17 or manifest['python'] != '3.11'
                or not re.fullmatch(r'[0-9a-f]{64}', manifest['sha256'])
                # Los índices ya publicados pueden carecer de esta huella adicional.
                or ('md5' in manifest and not re.fullmatch(r'[0-9a-f]{32}', manifest['md5']))
                or type(manifest['size']) is not int or not 0 < manifest['size'] <= MAX_ZIP):
            raise ValueError('La entrega no corresponde al proyecto o a Odoo 17 / CPython 3.11.')
        return manifest
    except (KeyError, TypeError, InvalidSignature) as error:
        raise ValueError('El índice de la entrega no es válido o su firma no coincide.') from error

# La huella del ZIP completo existe solo en el índice externo. Dentro de
# cada módulo se guarda un inventario que puede verificar Odoo tras extraerlo.
INTEGRITY_FILE = 'xas_integrity.json'


def sign_module_files(package, product, signing_key):
    """Agrega un inventario firmado por módulo al ZIP generado en ADMIN."""
    with zipfile.ZipFile(package) as archive:
        modules = [RUNTIME, *inspect_zip(archive, product)]
        inventories = {name: {} for name in modules}
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            module, relative = entry.filename.split('/', 1)
            if relative == INTEGRITY_FILE:
                raise ValueError('El paquete de entrada contiene un inventario reservado.')
            inventories[module][relative] = hashlib.sha256(archive.read(entry)).hexdigest()
    # Se agrega después de ofuscar para que las huellas sean de los bytes
    # efectivamente distribuidos, incluidos los manifiestos y controladores.
    with zipfile.ZipFile(package, 'a', zipfile.ZIP_DEFLATED) as archive:
        for module, files in inventories.items():
            payload = dict(schema=1, product=product, module=module, files=files)
            signature = base64.urlsafe_b64encode(signing_key.sign(canonical(payload))).decode().rstrip('=')
            envelope = dict(integrity=payload, signature=signature)
            archive.writestr(f'{module}/{INTEGRITY_FILE}',
                             json.dumps(envelope, sort_keys=True, indent=2) + '\n')


def verify_module_files(folder, product, module, public_key):
    """Valida la firma y vuelve a calcular las huellas del código que leerá Odoo."""
    try:
        with (folder / INTEGRITY_FILE).open('rb') as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError('Inventario demasiado grande.')
        envelope = json.loads(raw)
        payload, signature = envelope['integrity'], envelope['signature']
        signature_bytes = decode(signature)
        # Exige la representación canónica para rechazar cambios de caracteres
        # incluso si un decodificador tolera más de una representación Base64.
        if base64.urlsafe_b64encode(signature_bytes).decode().rstrip('=') != signature:
            raise ValueError('Formato de firma alterado.')
        Ed25519PublicKey.from_public_bytes(decode(public_key)).verify(signature_bytes, canonical(payload))
        if (payload['schema'] != 1 or payload['product'] != product or payload['module'] != module
                or '__manifest__.py' not in payload['files']):
            raise ValueError('Inventario de otro módulo o proyecto.')
    except (OSError, KeyError, TypeError, ValueError, InvalidSignature) as error:
        raise ValueError(f'Firma de integridad ausente o alterada en {module}.') from error

    for relative, expected in payload['files'].items():
        path = PurePosixPath(relative)
        if path.is_absolute() or '..' in path.parts or path.as_posix() != relative:
            raise ValueError(f'Ruta de inventario inválida en {module}.')
        candidate = folder / relative
        # Los enlaces dentro del addon no deben redirigir la comprobación a
        # una copia distinta de la que se entregó.
        if any((folder / Path(*path.parts[:i])).is_symlink() for i in range(1, len(path.parts) + 1)):
            raise ValueError(f'Archivo alterado en {module}: {relative}.')
        try:
            with candidate.open('rb') as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        except OSError as error:
            raise ValueError(f'Archivo faltante en {module}: {relative}.') from error
        if actual != expected:
            raise ValueError(f'Archivo alterado en {module}: {relative}.')
    for candidate in folder.rglob('*.py'):
        relative = candidate.relative_to(folder).as_posix()
        if relative not in payload['files']:
            raise ValueError(f'Archivo Python no incluido en la entrega de {module}: {relative}.')
    return signature
