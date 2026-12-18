"""Exporta el módulo administrador de Odoo 19 con el generador y la plantilla cliente."""
import argparse
from pathlib import Path
import shutil


def xas_export(xas_output, xas_update=False):
    """Copia el administrador y las piezas del generador que necesita al instalarse."""
    xas_root = Path(__file__).resolve().parent
    xas_source = xas_root / 'server_addons/xas_as_shield_license_server'
    xas_output = Path(xas_output)
    if xas_output.exists() and not xas_update:
        raise ValueError('La carpeta de salida debe ser nueva.')
    shutil.copytree(xas_source, xas_output, dirs_exist_ok=xas_update, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    xas_package = xas_output / 'xas_generator/as_shield'
    xas_package.mkdir(parents=True, exist_ok=xas_update)
    # Incluye el generador manual. La automatización de Git se ejecuta por separado.
    for xas_name in ('__init__.py', 'builder.py', 'encryption.py', 'licensing.py', 'manual.py', 'releases.py', 'update.py'):
        shutil.copy2(xas_root / 'src/as_shield' / xas_name, xas_package / xas_name)
    shutil.copytree(xas_root / 'src/as_shield/odoo_client', xas_package / 'odoo_client', dirs_exist_ok=xas_update, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    return xas_output


if __name__ == '__main__':
    xas_parser = argparse.ArgumentParser(description=__doc__)
    xas_parser.add_argument('xas_output')
    xas_parser.add_argument('--update', action='store_true')
    xas_args = xas_parser.parse_args()
    print(xas_export(xas_args.xas_output, xas_args.update))
