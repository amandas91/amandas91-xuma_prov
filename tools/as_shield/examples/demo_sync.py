"""Demostración enteramente local con repositorios nuevos y un módulo real opcional."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from as_shield.sync import sync


def git(repo, *args):
    result = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgSign=false', '-C', str(repo), *args], capture_output=True, text=True, check=True)
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--module', type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    source, client = root / 'source', root / 'client.git'
    source.mkdir()
    client.mkdir()
    git(source, 'init', '--initial-branch=main')
    git(source, 'config', 'user.name', 'Prueba AS Shield')
    git(source, 'config', 'user.email', 'demo@localhost')
    git(client, 'init', '--bare')
    modules = source / 'custom_addons'
    modules.mkdir()
    if args.module:
        shutil.copytree(args.module, modules / args.module.name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.git'))
    else:
        simple = modules / 'initial_demo'
        simple.mkdir()
        (simple / '__manifest__.py').write_text("{'name': 'Initial demo', 'data': []}\n")
        (simple / '__init__.py').write_text('VALUE = 1\n')
    def commit(message):
        git(source, 'add', '-A')
        git(source, 'commit', '--allow-empty', '-m', message)
        return git(source, 'rev-parse', 'HEAD')
    first = commit('Primera entrega completa')
    config = {'source_id': 'demo/local', 'source_branch': 'main', 'destination_branch': 'shielded/main',
              'module_roots': ['custom_addons'], 'bootstrap': 'tip'}
    (root / 'config.json').write_text(json.dumps(config, indent=2))
    initial = sync(source, config, root / 'first-run', str(client), publish=True)
    (source / 'README.txt').write_text('Documento privado, no se entrega al cliente.\n')
    second = commit('Cambio fuera de módulos: igualmente tendrá su commit recíproco')
    added = modules / 'as_shield_demo'
    added.mkdir()
    (added / '__manifest__.py').write_text("{'name': 'AS Shield Demo', 'version': '17.0.1.0.0', 'depends': ['base'], 'data': [], 'license': 'LGPL-3'}\n")
    (added / '__init__.py').write_text('VALUE = 42\n')
    (added / 'resource.txt').write_text('Recurso de prueba\n')
    third = commit('Módulo nuevo completo')
    (added / 'resource.txt').unlink()
    fourth = commit('Eliminación de un recurso')
    batch = sync(source, config, root / 'batch-run', str(client), publish=True)
    retry = sync(source, config, root / 'retry-run', str(client), publish=True)
    mappings = initial['mappings'] + batch['mappings']
    assert [m['source'] for m in mappings] == [first, second, third, fourth]
    assert retry['status'] == 'up-to-date' and not retry['mappings']
    assert git(client, 'rev-list', '--count', 'shielded/main') == '4'
    tree = git(client, 'ls-tree', '-r', '--name-only', 'shielded/main')
    assert 'as_shield_demo/__init__.py' in tree
    assert 'resource.txt' not in tree and 'README.txt' not in tree
    result = {'status': 'passed', 'source_commits': 4, 'protected_commits': 4,
              'batched_commits_processed': 3, 'duplicate_commits_on_retry': 0,
              'new_module_included': True, 'deleted_resource_removed': True,
              'unselected_private_document_excluded': True, 'published_only_to_local_bare_repository': True,
              'mappings': mappings}
    (root / 'demo-result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
