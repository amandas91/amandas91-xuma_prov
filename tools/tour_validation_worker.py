"""Servicio serial de comprobación; ejecutar con el Python del servidor TU ERP."""
import argparse
import json
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from datetime import timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import odoo
import odoo.service.server
from odoo import api, fields, SUPERUSER_ID
from odoo.modules.registry import Registry
from odoo.exceptions import UserError

LOGGER = logging.getLogger('xas.tour.browser')
STOP = False


def stop(*_args):
    global STOP
    STOP = True


def run_browser(data):
    process = subprocess.Popen([os.environ.get('XAS_BROWSER_PYTHON', sys.executable),
        str(Path(__file__).with_name('tour_browser_probe.py'))], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        output, _stderr = process.communicate(json.dumps(data), timeout=240)
        return json.loads(output) if process.returncode == 0 else {
            'ok': False, 'evidence': [], 'error': 'El proceso de navegador terminó inesperadamente.'}
    except subprocess.TimeoutExpired:
        # Mata sólo el grupo creado para esta prueba, incluidos sus hijos Chromium.
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return {'ok': False, 'evidence': [], 'error': 'La comprobación superó el límite de cuatro minutos.'}


def run_job(registry, source_id, claim):
    for attempt in range(1, 3):
        login = None
        try:
            with registry.cursor() as cursor:
                env = api.Environment(cursor, SUPERUSER_ID, {})
                source = env['xas.ai.source'].browse(source_id).exists()
                if (not source or source.xas_tour_browser_state != 'running'
                        or source.xas_tour_browser_started != claim
                        or source.xas_tour_browser_snapshot != source._browser_snapshot()):
                    return
                payload = json.loads(source.xas_tour_browser_payload)
                source._validate_tour_candidate(payload['steps'])
                login = source._browser_login()
                source._browser_write({'xas_tour_browser_attempts': attempt})
                cursor.commit()
            result = run_browser({**login, 'steps': payload['steps']})
        except UserError as error:
            # Errores funcionales controlados: explicar el bloqueo sin exponer
            # stderr, credenciales ni la URL temporal de acceso a la demo.
            result = {'ok': False, 'evidence': [], 'error': str(error)[:2000]}
        except Exception:
            # Nunca registrar stderr, token, URL de acceso ni datos de campos.
            result = {'ok': False, 'evidence': [], 'error': 'No se pudo completar la comprobación del navegador.'}
        finally:
            if login:
                with Registry(login['database']).cursor() as cursor:
                    sandbox = api.Environment(cursor, SUPERUSER_ID, {})
                    sandbox['xas.tuerp.access.token'].browse(login['token_id']).write({
                        'xas_used': True, 'xas_expires_at': fields.Datetime.now()})
                    cursor.commit()
        with registry.cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            source = env['xas.ai.source'].browse(source_id).exists()
            if (not source or source.xas_tour_browser_state != 'running'
                    or source.xas_tour_browser_started != claim
                    or source.xas_tour_browser_snapshot != source._browser_snapshot()):
                return
            if not result.get('ok') and attempt < 2 and result.get('failed_step') and not payload.get('human_review'):
                try:
                    title, steps = source._generate_tour_proposal(env['xas.ai.agent'], correction=json.dumps({
                        'browser_validation': result, 'previous_proposal': payload}, ensure_ascii=False))
                    source._validate_tour_candidate(steps)
                    source._browser_write({'xas_tour_browser_payload': json.dumps(
                        {'title': title, 'steps': steps}, ensure_ascii=False)})
                    cursor.commit()
                    continue
                except UserError as error:
                    result['correction_error'] = str(error)[:2000]
                    result['correction_kind'] = getattr(error, 'kind', 'validation')
                    result['correction'] = 'No se corrigieron los pasos: ' + str(error)[:2000]
                except Exception:
                    result['correction'] = 'La IA no consiguió corregir los pasos; se conserva el recorrido anterior.'
            source._browser_finish(result)
            cursor.commit()
            LOGGER.info('Comprobación %s terminada: %s', source_id, 'válida' if result.get('ok') else 'fallida')
            return


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--database', default='ADMIN_TU_ERP')
    args = parser.parse_args()
    odoo.tools.config.parse_config(['-c', args.config, '-d', args.database, '--no-http'])
    odoo.service.server.load_server_wide_modules()
    registry = Registry(args.database)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with registry.cursor() as lock:
        lock.execute("SELECT pg_try_advisory_lock(hashtext('xas-tour-browser-worker'))")
        if not lock.fetchone()[0]:
            raise RuntimeError('Ya hay un navegador de comprobación en ejecución.')
        while not STOP:
            try:
                # Aplicar cambios de ajustes realizados por otros trabajadores HTTP.
                registry = registry.check_signaling()
                with registry.cursor() as cursor:
                    env = api.Environment(cursor, SUPERUSER_ID, {})
                    stale = env['xas.ai.source'].search([('xas_tour_browser_state', '=', 'running'),
                        ('xas_tour_browser_started', '<', fields.Datetime.now() - timedelta(minutes=15))])
                    stale._browser_write({'xas_tour_browser_state': 'failed',
                        'xas_tour_generation': 'failed',
                        'xas_tour_browser_report': 'La comprobación se interrumpió. Vuelve a solicitarla.'})
                    cursor.execute("SELECT id FROM xas_ai_source WHERE xas_tour_browser_state='queued' "
                                   'ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1')
                    row = cursor.fetchone()
                    claim = fields.Datetime.now()
                    if row:
                        env['xas.ai.source'].browse(row[0])._browser_write({
                            'xas_tour_browser_state': 'running', 'xas_tour_browser_started': claim})
                    cursor.commit()
                if row:
                    run_job(registry, row[0], claim)
                else:
                    time.sleep(10)
            except Exception:
                LOGGER.error('Error del servicio de comprobación; se reintentará en 10 segundos.')
                time.sleep(10)


if __name__ == '__main__':
    main()
