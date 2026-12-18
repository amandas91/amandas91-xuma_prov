"""Construcción aislada: nunca importa ni ejecuta el módulo de entrada."""

# Recorre el código fuente, aplica la política de protección y prepara una carpeta
# temporal de salida. El reporte describe los archivos que terminaron en la entrega.
import ast
import base64
import fnmatch
import hashlib
import io
import json
import marshal
import re
from pathlib import Path
import shutil
import sys
import tempfile
import tokenize
import zlib

from . import __version__
from .encryption import PRIVATE_LOGIC, encrypt_private

IGNORED = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache'}


def protect_python(source: bytes, filename: str) -> bytes:
    """Compila el código sin ejecutarlo y lo empaca como bytecode para CPython."""
    if sys.implementation.name != 'cpython':
        raise ValueError('La construcción requiere CPython')
    code = compile(source, filename, 'exec', dont_inherit=True, optimize=0)
    payload = base64.b85encode(zlib.compress(marshal.dumps(code), level=9))
    # Conserva el encabezado de comentarios, por ejemplo avisos de licencia.
    encoding, _ = tokenize.detect_encoding(io.BytesIO(source).readline)
    header = []
    for line in source.decode(encoding).splitlines():
        if line.lstrip().startswith('#') or not line.strip():
            # La salida siempre es UTF-8: sustituir la declaración anterior.
            if 'coding' not in line:
                header.append(line)
        else:
            break
    wrapper = (
        '# -*- coding: utf-8 -*-\n'
        + '\n'.join(header) + '\n'
        f'# AS Shield {__version__} — bytecode empaquetado, protección limitada.\n'
        + f"if (__import__('sys').implementation.name, __import__('sys').implementation.cache_tag) != {('cpython', sys.implementation.cache_tag)!r}:\n"
        + f"    raise RuntimeError('AS Shield: se requiere CPython {sys.version_info.major}.{sys.version_info.minor}; reconstruya para su entorno')\n"
        + f"exec(__import__('marshal').loads(__import__('zlib').decompress(__import__('base64').b85decode({payload!r}))), globals())\n"
    )
    return wrapper.encode('utf-8')


def literal_python_files(source: Path) -> set:
    """Los archivos Python declarados como datos deben seguir siendo texto literal."""
    # Consulta el manifiesto para separar archivos de datos de Python ejecutable.
    manifest = ast.literal_eval((source / '__manifest__.py').read_text(encoding='utf-8-sig'))
    if not isinstance(manifest, dict):
        raise ValueError(f'Manifiesto inválido: {source.name}')
    preserve = {'__manifest__.py', '__openerp__.py'}
    for key in ('data', 'demo', 'init_xml', 'update_xml', 'demo_xml'):
        for name in manifest.get(key, []):
            path = Path(name)
            if path.is_absolute() or '..' in path.parts:
                raise ValueError(f'Ruta de datos fuera del módulo: {name}')
            if path.suffix == '.py':
                preserve.add(path.as_posix())
    return preserve


def build(sources, output, preserve=(), xas_licensing=None, source_commit=None):
    """Construye módulos completos, agrega el validador y publica la salida de forma atómica."""
    if source_commit is not None and not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', source_commit):
        raise ValueError('Indica el SHA completo del commit de origen.')
    if xas_licensing is not None:
        from .licensing import xas_validate_policy
        xas_licensing = xas_validate_policy(xas_licensing)
    paths = [Path(p).resolve() for p in sources]
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('La salida debe ser una ruta nueva')
    if len({p.name for p in paths}) != len(paths):
        raise ValueError('Los módulos de entrada deben tener nombres únicos')
    for path in paths:
        if not (path / '__manifest__.py').is_file():
            raise ValueError(f'No es un módulo Odoo: {path}')
        if output.resolve() == path or path in output.resolve().parents:
            raise ValueError('La salida debe estar fuera de todos los módulos de entrada')
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {'tool': 'as-shield', 'version': __version__, 'python': sys.version,
              'cache_tag': sys.implementation.cache_tag, 'modules': []}
    if source_commit:
        report['source_commit'] = source_commit
    # Prepara la entrega junto a su destino. El renombrado final publica el árbol completo.
    with tempfile.TemporaryDirectory(prefix='.as-shield-', dir=output.parent) as temp:
        stage = Path(temp) / 'release'
        stage.mkdir()
        for source in paths:
            literals = literal_python_files(source)
            entries = []
            licensed_manifest, hook = (None, None)
            if xas_licensing:
                from .licensing import xas_manifest_and_hook
                licensed_manifest, hook = xas_manifest_and_hook((source / '__manifest__.py').read_text(encoding='utf-8-sig'), source.name, xas_licensing)
            for path in sorted(source.rglob('*')):
                relative = path.relative_to(source)
                if set(relative.parts) & IGNORED:
                    continue
                if path.is_symlink():
                    raise ValueError(f'No se admiten enlaces simbólicos: {relative}')
                if not path.is_file() or path.suffix in ('.pyc', '.pyo'):
                    continue
                destination = stage / source.name / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                data = path.read_bytes()
                # Los recursos y datos de Odoo deben seguir legibles. Python ejecutable puede compilarse.
                plain = (path.suffix != '.py' or relative.as_posix() in literals
                         or any(fnmatch.fnmatchcase(relative.as_posix(), p) for p in preserve))
                if relative.as_posix() == PRIVATE_LOGIC:
                    # La presencia del archivo explícito obliga a cifrar. Nunca copiarlo
                    # ni volver al modo bytecode si falta una clave.
                    if not xas_licensing or relative.as_posix() in literals:
                        raise ValueError(f'{source.name}/{PRIVATE_LOGIC} requiere licencia y no puede declararse como dato.')
                    generated, variable = encrypt_private(data, source.name, xas_licensing)
                    destination.write_bytes(generated)
                    entries.append({'path': relative.as_posix(), 'mode': 'encrypted',
                                    'key_variable': variable,
                                    'source_sha256': hashlib.sha256(data).hexdigest(),
                                    'output_sha256': hashlib.sha256(generated).hexdigest()})
                    continue
                # Inserta controles de licencia antes de compilar o copiar el Python resultante.
                transformed = data
                if xas_licensing and path.name != '__manifest__.py' and path.suffix == '.py' and relative.as_posix() not in (literals - {'__manifest__.py', '__openerp__.py'}):
                    from .licensing import xas_instrument
                    transformed = xas_instrument(data, source.name, xas_licensing, str(relative))
                    if relative.as_posix() == '__init__.py':
                        transformed += hook
                generated = (licensed_manifest if xas_licensing and relative.as_posix() == '__manifest__.py' else transformed) if plain else protect_python(transformed, f'{source.name}/{relative.as_posix()}')
                destination.write_bytes(generated)
                shutil.copymode(path, destination)
                entries.append({'path': relative.as_posix(), 'mode': 'copied' if plain else 'protected',
                                'source_bytes': len(data), 'output_bytes': len(generated),
                                'source_sha256': hashlib.sha256(data).hexdigest(),
                                'output_sha256': hashlib.sha256(generated).hexdigest()})
            if xas_licensing and not (source / '__init__.py').exists():
                (stage / source.name / '__init__.py').write_bytes(protect_python(hook, f'{source.name}/__init__.py'))
            report['modules'].append({'name': source.name, 'files': entries})
        if xas_licensing:
            from .licensing import xas_runtime_source
            runtime = xas_runtime_source()
            if (stage / 'xas_as_shield_license').exists():
                raise ValueError('El nombre xas_as_shield_license está reservado para el componente de licencia')
            # El cliente recibe su validador y la política pública del producto.
            target = stage / 'xas_as_shield_license'
            shutil.copytree(runtime, target, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            # El cron cliente usa el mismo verificador que la herramienta de descarga.
            for helper in ('update.py', 'releases.py'):
                shutil.copy2(Path(__file__).with_name(helper), target / helper)
            catalog_policy = dict(xas_licensing, xas_probe_module=xas_licensing.get('xas_probe_module', paths[0].name if paths else '*'))
            # El catálogo indica qué módulos necesitan una clave de entrega además del permiso general.
            encrypted_modules = [module['name'] for module in report['modules']
                                 if any(entry['mode'] == 'encrypted' for entry in module['files'])]
            if encrypted_modules:
                catalog_policy['xas_encrypted_modules'] = encrypted_modules
            if xas_licensing.get('xas_integrity_required'):
                catalog_policy['xas_integrity_modules'] = [module['name'] for module in report['modules']]
            # El catálogo lleva la política pública del producto, la URL de ADMIN
            # y la clave pública. Las credenciales van en la base del cliente.
            (target / 'xas_catalog.json').write_text(json.dumps({xas_licensing['xas_product']: catalog_policy}, sort_keys=True))
            for path in target.rglob('*.py'):
                if path.name != '__manifest__.py':
                    path.write_bytes(protect_python(path.read_bytes(), 'xas_as_shield_license/' + path.relative_to(target).as_posix()))
            report['xas_licensing'] = {'xas_product': xas_licensing['xas_product'], 'xas_server_url': xas_licensing['xas_server_url'], 'runtime': 'xas_as_shield_license'}
        # El reporte describe la compilación para diagnóstico. El empaquetador decide si lo conserva.
        (stage / 'build-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        stage.rename(output)
    return report
