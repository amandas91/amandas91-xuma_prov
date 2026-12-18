"""Ensayo Odoo 17 real. Solo bases efímeras, claves sintéticas y HTTP loopback."""
import ast
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from as_shield.builder import build
from as_shield.licensing import xas_runtime_source
import importlib.util
from importlib.metadata import version

XAS_TOOL_ROOT = Path(__file__).resolve().parents[3]
XAS_ROOT = Path(os.environ.get('XAS_MLA_SOURCE', str(XAS_TOOL_ROOT / '.xas_sources/MLA')))
XAS_MODULES = ['xas_user_mass_group', 'mx_grupo_mla_company_logo']


def xas_main():
    if platform.system() != 'Linux':
        raise SystemExit('Este ensayo exige Linux; usa Docker Compose según README.md.')
    xas_evidence = Path(os.environ.get('XAS_EVIDENCE', '/evidence'))
    xas_evidence.mkdir(parents=True, exist_ok=True)
    xas_report = {'status': 'running', 'platform': platform.platform(), 'python': sys.version,
                  'odoo_ref': os.environ.get('XAS_ODOO_REF'),
                  'source_sha': os.environ.get('XAS_SOURCE_SHA', 'unrecorded'),
                  'dependencies': {xas_name: version(xas_name) for xas_name in ['cryptography', 'requests', 'psycopg2']},
                  'modules': XAS_MODULES, 'steps': [], 'scope': 'Odoo Community 17; servidor de licencias sintético'}
    xas_spec = importlib.util.spec_from_file_location('xas_protocol', xas_runtime_source() / 'protocol.py')
    xas_protocol = importlib.util.module_from_spec(xas_spec)
    xas_spec.loader.exec_module(xas_protocol)
    xas_private = Ed25519PrivateKey.generate()
    xas_public = xas_protocol.xas_b64(xas_private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw))
    xas_mode = {'value': 'allow', 'requests': 0}

    class XasHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Nunca escribir claves de activación ni cuerpos HTTP.

        def do_POST(self):
            if self.path != '/xas-as-shield/v1/xas_lease':
                self.send_error(404)
                return
            xas_mode['requests'] += 1
            if xas_mode['value'] == 'offline':
                self.send_error(503)
                return
            xas_data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if xas_data.get('xas_activation_key') != 'xas-synthetic-only':
                self.send_error(403)
                return
            try:
                xas_protocol.xas_verify_installation(xas_data)
            except ValueError:
                self.send_error(400)
                return
            xas_now = int(time.time())
            xas_payload = {xas_k: xas_data[xas_k] for xas_k in
                           ('xas_license_id', 'xas_database_id', 'xas_product', 'xas_nonce', 'xas_installation_id')}
            xas_payload.update(xas_version=2, xas_allow=xas_mode['value'] != 'denied',
                               xas_issued_at=xas_now, xas_refresh_after=xas_now + 1800,
                               xas_expires_at=xas_now + 3600,
                               xas_modules=['other_module'] if xas_mode['value'] == 'missing-module' else XAS_MODULES)
            xas_signature = xas_protocol.xas_b64(xas_private.sign(xas_protocol.xas_canonical(xas_payload)))
            if xas_mode['value'] == 'bad-signature':
                xas_signature = xas_protocol.xas_b64(b'0' * 64)
            xas_body = json.dumps({'xas_payload': xas_payload, 'xas_signature': xas_signature}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(xas_body)))
            self.end_headers()
            self.wfile.write(xas_body)

    xas_server = ThreadingHTTPServer(('127.0.0.1', 0), XasHandler)
    threading.Thread(target=xas_server.serve_forever, daemon=True).start()
    xas_policy = {'xas_product': 'mla', 'xas_public_key': xas_public, 'xas_test_local_http': True,
                  'xas_server_url': 'http://127.0.0.1:' + str(xas_server.server_port)}
    xas_db = 'xas_shield_' + os.urandom(6).hex()
    xas_work = Path(tempfile.mkdtemp(prefix='xas-shield-linux-'))
    xas_release = xas_work / 'release'
    xas_base = [sys.executable, '/opt/odoo/odoo-bin']
    xas_args = ['--db_host=db', '--db_user=xas', '--db_password=xas-test-only', '-d', xas_db,
                '--addons-path=/opt/odoo/addons,' + str(xas_release),
                '--data-dir=' + str(xas_work / 'data'), '--max-cron-threads=0', '--no-http']

    def xas_command(xas_name, xas_command, xas_input=None, xas_expected=None):
        xas_result = subprocess.run(xas_command, input=xas_input, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=480)
        (xas_evidence / (xas_name + '.txt')).write_text(xas_result.stdout)
        xas_ok = xas_result.returncode == 0 and (not xas_expected or xas_expected in xas_result.stdout)
        xas_report['steps'].append({'name': xas_name, 'passed': xas_ok, 'exit_code': xas_result.returncode})
        if not xas_ok:
            raise AssertionError('Falló ' + xas_name + '; consulta su evidencia.')
        print('PASS ' + xas_name, flush=True)

    def xas_shell(xas_name, xas_code):
        xas_command(xas_name, xas_base + ['shell'] + xas_args,
                    xas_code + '\nprint("XAS_SCENARIO_OK")\n', 'XAS_SCENARIO_OK')

    xas_common = '''
import json, time
from unittest.mock import patch
from odoo.exceptions import UserError
from odoo.addons.xas_as_shield_license.guard import xas_ensure_authorized
from odoo.addons.xas_as_shield_license.models.license import xas_catalog
xas_policy = xas_catalog()['mla']
xas_client = env['xas.as.shield.license.client']
xas_key = xas_client._xas_cache_key('mla')
def xas_reset():
    env.cr._xas_as_shield_permits = {}
def xas_reject(xas_call, xas_message):
    try:
        xas_call()
    except UserError as xas_exc:
        assert xas_message in str(xas_exc), str(xas_exc)
    else:
        raise AssertionError('Se esperaba rechazo de licencia')
'''
    try:
        # Generar todos los módulos reales; instalar una muestra Community sin dependencias Enterprise.
        xas_sources = sorted(xas_p.parent for xas_p in XAS_ROOT.glob('*/__manifest__.py'))
        xas_build_report = build(xas_sources, xas_release, xas_licensing=xas_policy)
        shutil.copyfile(xas_release / 'build-report.json', xas_evidence / 'build-report.json')
        for xas_module in xas_sources:
            xas_manifest = ast.literal_eval((xas_release / xas_module.name / '__manifest__.py').read_text())
            assert 'xas_as_shield_license' in xas_manifest['depends']
        xas_report['steps'].append({'name': 'generate-all-real-modules', 'passed': True,
                                    'count': len(xas_build_report['modules'])})
        xas_command('clean-validator-install', xas_base + xas_args + ['-i', 'xas_as_shield_license',
                    '--without-demo=all', '--stop-after-init'])
        xas_shell('configure-synthetic-license', "env['xas.as.shield.license.client'].create({'xas_product':'mla', 'xas_license_id':'xas-linux-test', 'xas_activation_key':'xas-synthetic-only'})\nenv.cr.commit()")
        xas_mode['value'] = 'offline'
        # Installation is structural; missing online authorization must redirect and block use.
        xas_shell('offline-install-redirects-and-blocks', xas_common + '''
xas_module = env['ir.module.module'].search([('name', '=', 'xas_user_mass_group')])
xas_action = xas_module.button_immediate_install()
assert xas_action.get('url') == '/xas-shield/activation', xas_action
assert env['ir.module.module'].search([('name', '=', 'xas_user_mass_group')]).state == 'installed'
xas_reset()
xas_reject(lambda: xas_ensure_authorized(env, xas_policy, 'xas_user_mass_group'), 'No existe autorización')
''')
        xas_mode['value'] = 'allow'
        xas_command('clean-real-modules-install', xas_base + xas_args + ['-i', ','.join(XAS_MODULES),
                    '--without-demo=all', '--stop-after-init'])
        # Instalar ya no autoriza el uso: reproducimos el botón de activación.
        # La validación explícita evita además esperar el reintento que dejó
        # la simulación sin conexión de la etapa anterior.
        xas_shell('activate-after-offline-setup', xas_common + '''
env['xas.as.shield.license.client'].search([('xas_product', '=', 'mla')]).xas_action_validate()
''')
        xas_shell('real-behavior-and-persistence', xas_common + '''
xas_company = env['res.company'].browse(1).with_context(bin_size=False)
xas_logo = xas_company.get_logo_for_navbar()
assert isinstance(xas_logo, str) and xas_logo
import base64
assert base64.b64decode(xas_logo) == base64.b64decode(xas_company.logo_web)
xas_group = env['res.groups'].create({'name': 'XAS Linux persistence', 'color_code': '#123456'})
env['ir.config_parameter'].set_param('xas.validation.group_id', str(xas_group.id))
assert env['user.mass.group.wizard'].default_get(['group_ids'])['group_ids']
env.cr.commit()
''')
        # Cambio controlado en copia temporal: probar actualización XML y versión.
        xas_update_source = xas_work / 'update-source' / 'xas_user_mass_group'
        shutil.copytree(XAS_ROOT / 'xas_user_mass_group', xas_update_source)
        xas_manifest_path = xas_update_source / '__manifest__.py'
        xas_manifest = ast.literal_eval(xas_manifest_path.read_text())
        xas_manifest['version'] = '17.0.99.0.1'
        xas_manifest_path.write_text(repr(xas_manifest))
        xas_view = xas_update_source / 'views/user_mass_group_views.xml'
        xas_view.write_text(xas_view.read_text().replace('Asignamiento masivo de grupos', 'XAS Linux actualización v2'))
        xas_updated_sources = [xas_update_source if xas_p.name == 'xas_user_mass_group' else xas_p
                               for xas_p in xas_sources]
        xas_next = xas_work / 'release-next'
        build(xas_updated_sources, xas_next, xas_licensing=xas_policy)
        shutil.copyfile(xas_next / 'build-report.json', xas_evidence / 'update-build-report.json')
        shutil.rmtree(xas_release)
        xas_next.rename(xas_release)
        xas_command('update-real-modules', xas_base + xas_args + ['-u', ','.join(['xas_as_shield_license'] + XAS_MODULES),
                    '--without-demo=all', '--stop-after-init'])
        xas_shell('verify-update', xas_common + '''
xas_id = int(env['ir.config_parameter'].get_param('xas.validation.group_id'))
assert env['res.groups'].browse(xas_id).read(['color_code'])[0]['color_code'] == '#123456'
for xas_name in ['xas_as_shield_license', 'xas_user_mass_group', 'mx_grupo_mla_company_logo']:
    assert env['ir.module.module'].search([('name', '=', xas_name)]).state == 'installed'
assert env['ir.module.module'].search([('name', '=', 'xas_user_mass_group')]).latest_version == '17.0.99.0.1'
assert env.ref('xas_user_mass_group.action_user_mass_group_wizard').name == 'XAS Linux actualización v2'
assert env['res.company'].browse(1).get_logo_for_navbar() is not None
xas_reject(env['ir.module.module'].search([('name', '=', 'xas_as_shield_license')]).button_immediate_uninstall, 'obligatorio')
''')
        xas_mode['value'] = 'offline'
        xas_shell('offline-valid-lease', xas_common + '''
xas_reset()
assert env['res.company'].browse(1).get_logo_for_navbar() is not None
''')
        xas_shell('offline-install-with-valid-lease', xas_common + '''
xas_reject(lambda: xas_ensure_authorized(env, xas_policy, 'xas_user_mass_group', xas_install=True), 'instalación requiere conexión')
''')
        xas_shell('database-binding-real-method', xas_common + '''
env.cr.execute("SELECT value FROM ir_config_parameter WHERE key='database.uuid'")
xas_original_uuid = env.cr.fetchone()[0]
try:
    env.cr.execute("UPDATE ir_config_parameter SET value='xas-other-database' WHERE key='database.uuid'")
    env.cr.commit()
    xas_reset()
    xas_reject(lambda: env['res.company'].browse(1).get_logo_for_navbar(), 'otra base de datos')
finally:
    env.cr.execute("UPDATE ir_config_parameter SET value=%s WHERE key='database.uuid'", (xas_original_uuid,))
    env.cr.commit()
''')
        xas_shell('expired-lease-real-method-and-field', xas_common + '''
env.cr.execute('SELECT value FROM ir_config_parameter WHERE key=%s', (xas_key,))
xas_state = json.loads(env.cr.fetchone()[0])
xas_future = xas_state['xas_lease']['xas_payload']['xas_expires_at'] + 1
with patch('time.time', return_value=xas_future):
    xas_reset()
    xas_reject(lambda: env['res.company'].browse(1).get_logo_for_navbar(), 'Venció')
    xas_reject(lambda: env['res.groups'].browse(1).read(['color_code']), 'Venció')
''')
        # Restablecer reloj persistido por la comprobación de vencimiento.
        xas_mode['value'] = 'allow'
        xas_shell('online-renewal', xas_common + '''
xas_client.search([]).xas_action_validate()
xas_reset()
assert env['res.company'].browse(1).get_logo_for_navbar() is not None
''')
        xas_mode['value'] = 'missing-module'
        xas_shell('module-entitlement-real-method', xas_common + '''
xas_reject(lambda: xas_ensure_authorized(env, xas_policy, 'mx_grupo_mla_company_logo', xas_install=True), 'no está incluido')
xas_reset()
xas_reject(lambda: env['res.company'].browse(1).get_logo_for_navbar(), 'no está incluido')
''')
        for xas_mode_name, xas_expected_message in [('denied', 'no está autorizada'), ('bad-signature', 'respuesta válida')]:
            xas_mode['value'] = xas_mode_name
            xas_shell(xas_mode_name, xas_common + f'''
xas_reject(lambda: xas_ensure_authorized(env, xas_policy, 'xas_user_mass_group', xas_install=True), {xas_expected_message!r})
''')
        xas_report['status'] = 'passed'
    except Exception:
        xas_report['status'] = 'failed'
        (xas_evidence / 'failure.txt').write_text(traceback.format_exc())
        raise
    finally:
        xas_report['license_requests'] = xas_mode['requests']
        # Evidencia de artefactos, sin guardar clave privada ni datos de activación.
        if xas_release.exists():
            xas_report['artifact_sha256'] = {
                str(xas_p.relative_to(xas_release)): hashlib.sha256(xas_p.read_bytes()).hexdigest()
                for xas_p in sorted(xas_release.rglob('*')) if xas_p.is_file() and '__pycache__' not in xas_p.parts}
        (xas_evidence / 'result.json').write_text(json.dumps(xas_report, indent=2))
        xas_server.shutdown()
        # Compose elimina la base efímera con down -v; nunca tocar una base externa.
        shutil.rmtree(xas_work)


if __name__ == '__main__':
    xas_main()
