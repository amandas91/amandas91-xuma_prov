"""Construye el paquete de restauración de Día 0 en el servidor cliente."""

# Construye un archivo por base con su filestore, recopila los addons una sola vez
# y registra en el inventario qué copia corresponde a cada base.
import json
from pathlib import Path
import zipfile

from odoo import _
from odoo.exceptions import UserError
from odoo.modules.module import get_module_path
from odoo.service.db import dump_db


def build_backup(inventory, root, destination):
    """Escribe el ZIP de restauración sin cargar las copias de cada base en memoria."""
    names = sorted({name for modules in inventory.values() for name in modules})
    backups = []
    for number, name in enumerate(inventory, 1):
        # Usa un nombre de archivo fijo y registra el nombre real en el
        # inventario, incluso cuando contiene espacios o barras.
        path = root / f'base-{number}.zip'
        with path.open('wb') as stream:
            dump_db(name, stream)
        with zipfile.ZipFile(path) as database:
            if 'dump.sql' not in database.namelist() or database.testzip():
                raise UserError(_('El respaldo de %s no pasó la comprobación.', name))
        backups.append((name, path))
    with zipfile.ZipFile(root / 'addons.zip', 'w', zipfile.ZIP_DEFLATED) as addons:
        for name in [*names, 'xas_as_shield_license']:
            path = get_module_path(name)
            if not path or not (Path(path) / '__manifest__.py').is_file():
                raise UserError(_('No se encontró la carpeta activa de %s.', name))
            folder = Path(path).resolve()
            for entry in sorted(folder.rglob('*')):
                relative = entry.relative_to(folder)
                if '__pycache__' in relative.parts or entry.suffix == '.pyc':
                    continue
                if entry.is_symlink():
                    raise UserError(_('El módulo %s contiene enlaces internos y requiere respaldo manual.', name))
                if entry.is_file():
                    addons.write(entry, Path(name) / relative)
    with zipfile.ZipFile(destination, 'w') as package:
        for name, path in backups:
            package.write(path, 'bases/' + path.name)
        package.writestr('inventario.json', json.dumps({
            'bases': {path.name: name for name, path in backups},
            'modulos': inventory}, ensure_ascii=False, indent=2))
        package.write(root / 'addons.zip', 'addons.zip')

    with zipfile.ZipFile(destination) as package:
        if package.testzip() is not None:
            raise UserError(_('El paquete de restauración no pasó la comprobación.'))
