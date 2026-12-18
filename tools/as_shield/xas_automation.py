"""Coordina la entrega de MLA desde ADMIN con credenciales de GitHub en el entorno."""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from as_shield.sync import sync


def xas_api(xas_repo, xas_path, xas_method='GET', xas_data=None, xas_missing=False):
    """Consulta o actualiza GitHub con la credencial que recibe el proceso."""
    xas_request = urllib.request.Request('https://api.github.com/repos/' + xas_repo + '/' + xas_path,
        data=json.dumps(xas_data).encode() if xas_data is not None else None, method=xas_method,
        headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json',
                 'X-GitHub-Api-Version': '2022-11-28', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(xas_request, timeout=30) as xas_response:
            return json.load(xas_response)
    except urllib.error.HTTPError as xas_error:
        if xas_missing and xas_error.code == 404:
            return None
        raise RuntimeError('GitHub API rechazó ' + xas_method + ' (HTTP ' + str(xas_error.code) + ')') from None


def xas_main():
    """Recupera el estado privado, sincroniza MLA y guarda el avance de una publicación."""
    xas_parser = argparse.ArgumentParser()
    xas_parser.add_argument('--source-repo', required=True)
    xas_parser.add_argument('--output', required=True)
    xas_parser.add_argument('--central-repo', default='analytica-space/tuerp')
    xas_parser.add_argument('--publish', action='store_true')
    xas_args = xas_parser.parse_args()
    if xas_args.central_repo != 'analytica-space/tuerp':
        raise ValueError('El checkpoint sólo puede guardarse en el repositorio privado de ADMIN')
    xas_output = Path(xas_args.output)
    xas_output.mkdir(parents=True, exist_ok=False)
    xas_state_path = xas_output / 'checkpoint.json'
    # La rama privada de TU ERP guarda el punto de avance de la sincronización.
    xas_branch = 'xas-mla-sync-state'
    xas_remote_state = xas_api(xas_args.central_repo, 'contents/xas_mla_state.json?ref=' + xas_branch, xas_missing=True)
    if xas_remote_state:
        xas_state_path.write_bytes(base64.b64decode(xas_remote_state['content']))
    xas_config = json.loads((Path(__file__).resolve().parent / 'configs/mla.json').read_text())
    xas_report = sync(xas_args.source_repo, xas_config, xas_output / 'sync',
        destination='git@github.com:analytica-space/MLA.git', publish=xas_args.publish, xas_private_state=xas_state_path)
    if xas_report['status'] not in ('generated', 'up-to-date'):
        raise RuntimeError('El origen requiere revisión: ' + xas_report['status'])
    # Solo una publicación confirmada permite guardar el nuevo punto de avance.
    if xas_args.publish and xas_state_path.exists():
        xas_state = base64.b64encode(xas_state_path.read_bytes()).decode()
        if not xas_remote_state:
            xas_ref = xas_api(xas_args.central_repo, 'git/ref/heads/' + xas_branch, xas_missing=True)
            if not xas_ref:
                xas_main_ref = xas_api(xas_args.central_repo, 'git/ref/heads/main')
                xas_api(xas_args.central_repo, 'git/refs', 'POST', {'ref': 'refs/heads/' + xas_branch, 'sha': xas_main_ref['object']['sha']})
        xas_payload = {'message': '[UPD] xas_as_shield: save private MLA checkpoint', 'content': xas_state, 'branch': xas_branch}
        if xas_remote_state:
            xas_payload['sha'] = xas_remote_state['sha']
        xas_api(xas_args.central_repo, 'contents/xas_mla_state.json', 'PUT', xas_payload)
    xas_summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if xas_summary:
        with open(xas_summary, 'a') as xas_file:
            xas_file.write('## MLA: ' + xas_report['status'] + '\n\nCommits procesados: ' + str(len(xas_report['mappings'])) + '\n\n')
            if xas_args.publish:
                xas_file.write('[Descargar entrega](https://github.com/analytica-space/MLA/archive/refs/heads/shielded/licensed-development.zip)\n\n')
            else:
                xas_file.write('Vista previa: no se publicó ni se avanzó el checkpoint.\n\n')
            xas_file.write('Generador, informes, configuración y checkpoint permanecen en TUERP.\n')
    print(json.dumps({'status': xas_report['status'], 'published': xas_report['published'], 'commits': len(xas_report['mappings'])}))


if __name__ == '__main__':
    xas_main()
