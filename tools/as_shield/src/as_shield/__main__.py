"""Interfaz de construcción de uno o varios módulos completos."""
import argparse
import sys
import json
from pathlib import Path
from .builder import build


def main():
    """Lee los módulos y opciones del comando y llama al constructor."""
    # Separa la lectura de argumentos de la operación que ejecuta el comando.
    parser = argparse.ArgumentParser(description='AS Shield: empaqueta Python de módulos Odoo propios. Protección reversible; requiere el mismo CPython mayor/menor.')
    parser.add_argument('sources', nargs='+', help='Carpetas de módulos completos')
    parser.add_argument('-o', '--output', required=True, help='Carpeta de salida que aún no exista')
    parser.add_argument('--preserve', action='append', default=[], help='Patrón relativo que debe conservarse en texto; repetible')
    parser.add_argument('--license-policy', required=True, help='JSON público con producto, servidor y clave pública; sin credenciales')
    parser.add_argument('--source-commit', help='SHA completo del original exportado de Git')
    args = parser.parse_args()
    try:
        policy = json.loads(Path(args.license_policy).read_text()) if args.license_policy else None
        report = build(args.sources, args.output, args.preserve, xas_licensing=policy, source_commit=args.source_commit)
    except (ValueError, OSError, SyntaxError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1
    for module in report['modules']:
        protected = sum(entry['mode'] in {'protected', 'encrypted'} for entry in module['files'])
        print(f"{module['name']}: {protected} Python protegidos, {len(module['files']) - protected} recursos conservados")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
