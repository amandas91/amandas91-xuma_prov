"""Entrega manual por ZIP con el mismo generador de la sincronización con Git."""

# Recibe el ZIP original, la ruta de salida y la política desde el asistente.
# El resultado se devuelve al proceso de Odoo para mostrar los módulos incluidos.
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile
import zipfile

from .builder import build

xas_max_upload = 50 * 1024 * 1024
xas_max_unpacked = 250 * 1024 * 1024
xas_max_files = 5000


def xas_build_zip(xas_archive, xas_output, xas_policy):
    """Valida y extrae el ZIP original antes de construir la entrega de Odoo 17."""
    # El bytecode de entrega debe coincidir con CPython 3.11 del cliente.
    if sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 11):
        raise ValueError('La entrega Odoo 17 requiere CPython 3.11.')
    xas_archive, xas_output = Path(xas_archive), Path(xas_output)
    if xas_archive.stat().st_size > xas_max_upload:
        raise ValueError('El ZIP supera 50 MB.')
    if xas_output.exists():
        raise ValueError('La salida ya existe.')
    # La extracción y la compilación ocurren en una carpeta que se limpia al salir.
    with tempfile.TemporaryDirectory(prefix='xas-shield-') as xas_tmp:
        xas_root = Path(xas_tmp) / 'source'
        xas_root.mkdir()
        with zipfile.ZipFile(xas_archive) as xas_zip:
            xas_entries = xas_zip.infolist()
            if len(xas_entries) > xas_max_files or sum(xas_item.file_size for xas_item in xas_entries) > xas_max_unpacked:
                raise ValueError('El ZIP supera 5000 entradas o 250 MB descomprimidos.')
            xas_seen = set()
            for xas_item in xas_entries:
                xas_path = PurePosixPath(xas_item.filename)
                # Rechaza entradas que puedan escapar de la carpeta temporal, enlaces y cifrado de ZIP.
                xas_mode = xas_item.external_attr >> 16
                if (not xas_item.filename or '\\' in xas_item.filename or '\x00' in xas_item.filename
                        or xas_path.is_absolute() or '..' in xas_path.parts
                        or any(':' in xas_part for xas_part in xas_path.parts)
                        or stat.S_ISLNK(xas_mode) or xas_item.flag_bits & 1):
                    raise ValueError('El ZIP contiene rutas, enlaces o cifrado no permitidos.')
                xas_name = str(xas_path).casefold()
                if xas_name in xas_seen:
                    raise ValueError('El ZIP contiene rutas duplicadas.')
                xas_seen.add(xas_name)
                if any(xas_part in {'.git', '__pycache__', '__MACOSX'} for xas_part in xas_path.parts):
                    continue
                xas_target = xas_root.joinpath(*xas_path.parts)
                if xas_item.is_dir():
                    xas_target.mkdir(parents=True, exist_ok=True)
                    continue
                xas_target.parent.mkdir(parents=True, exist_ok=True)
                # Limita cada lectura al tamaño esperado y comprueba el tamaño real antes de escribir.
                with xas_zip.open(xas_item) as xas_stream:
                    xas_data = xas_stream.read(xas_item.file_size + 1)
                if len(xas_data) != xas_item.file_size:
                    raise ValueError('El tamaño descomprimido no coincide.')
                xas_target.write_bytes(xas_data)
        # Un manifiesto identifica la raíz del módulo. Se rechazan módulos anidados.
        xas_modules = sorted(xas_manifest.parent for xas_manifest in xas_root.rglob('__manifest__.py'))
        if not xas_modules or len(xas_modules) > 100:
            raise ValueError('Sube entre 1 y 100 módulos completos con __manifest__.py.')
        for xas_module in xas_modules:
            if not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]*', xas_module.name):
                raise ValueError('Nombre técnico de módulo inválido.')
            if any(xas_other in xas_module.parents for xas_other in xas_modules if xas_other != xas_module):
                raise ValueError('No se admiten módulos anidados dentro de otros módulos.')
        xas_release = Path(xas_tmp) / 'release'
        # El constructor aplica la política. Aquí se decide qué archivos salen en el ZIP.
        xas_report = build(xas_modules, xas_release, xas_licensing=xas_policy)
        with zipfile.ZipFile(xas_output, 'x', compression=zipfile.ZIP_DEFLATED) as xas_zip:
            for xas_path in sorted(xas_release.rglob('*')):
                # Conserva el reporte de compilación para diagnóstico interno.
                if xas_path.is_file() and xas_path != xas_release / 'build-report.json':
                    xas_zip.write(xas_path, xas_path.relative_to(xas_release).as_posix())
    return xas_report


def main():
    """Lee las rutas y la política del comando y construye el ZIP de entrega."""
    # Separa la lectura de argumentos de la operación que ejecuta el comando.
    xas_parser = argparse.ArgumentParser(description=__doc__)
    xas_parser.add_argument('xas_archive')
    xas_parser.add_argument('xas_output')
    xas_parser.add_argument('xas_policy')
    xas_args = xas_parser.parse_args()
    xas_policy = json.loads(Path(xas_args.xas_policy).read_text())
    xas_report = xas_build_zip(xas_args.xas_archive, xas_args.xas_output, xas_policy)
    print(json.dumps({'xas_modules': [xas_item['name'] for xas_item in xas_report['modules']], 'xas_python': '3.11'}))


if __name__ == '__main__':
    main()
