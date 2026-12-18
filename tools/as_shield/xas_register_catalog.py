"""Registra en ADMIN los manifiestos versionados sin importar módulos Python."""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler


class XasNoRedirect(HTTPRedirectHandler):
    # Una redirección no debe reenviar el token a otro servidor.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def xas_collect(root):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args])

    revision = git('rev-parse', 'HEAD').decode().strip()
    modules = []
    for path in git('ls-tree', '-r', '--name-only', '-z', revision).decode().split('\0'):
        manifest = Path(path)
        if manifest.name != '__manifest__.py' or not manifest.parent.name:
            continue
        # Leer del commit evita que un archivo no versionado o un enlace local
        # sustituya el contenido enviado a ADMIN.
        data = ast.literal_eval(git('show', f'{revision}:{path}').decode('utf-8-sig'))
        name = manifest.parent.name
        modules.append(dict(
            module=name, name=str(data.get('name') or name)[:200],
            description=str(data.get('summary') or data.get('description') or name)[:12000],
            manifest=path, revision=revision,
        ))
    return modules


def main():
    token = os.environ.get('XAS_CATALOG_API_KEY')
    if not token:
        print('Catálogo ADMIN pendiente de configurar: falta XAS_CATALOG_API_KEY.')
        return
    url = os.environ['XAS_CATALOG_ADMIN_URL'].rstrip('/')
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
        raise ValueError('Configura la URL HTTPS de ADMIN.')
    modules = xas_collect(Path(sys.argv[1]))
    opener = build_opener(XasNoRedirect())
    for start in range(0, len(modules), 100):
        request = Request(
            url + '/json/2/xas.as.shield.development/xas_register_mla_modules',
            data=json.dumps({'modules': modules[start:start + 100]}).encode(),
            headers={'User-Agent': 'XAS-Catalog/1.0', 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json',
                     'X-Odoo-Database': 'ADMIN_TU_ERP'},
        )
        with opener.open(request, timeout=30) as response:
            print(f'Fichas nuevas en ADMIN: {int(json.load(response))}')


if __name__ == '__main__':
    main()
