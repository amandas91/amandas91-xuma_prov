"""Integración en clon desechable: todas las respuestas HTTP son simuladas."""
import uuid
import json
from unittest.mock import patch
from types import SimpleNamespace
from odoo import api, SUPERUSER_ID
from odoo.exceptions import AccessError, ValidationError
from odoo.addons.xas_as_ai_agent.models import provider_limits
from odoo.addons.xas_as_ai_agent.models.ai_responses import ProviderError

assert env.cr.dbname.startswith('xas_knowledge_test_')
params = env['ir.config_parameter'].sudo()
params.set_param('xas_tu_erp_base.admin_db', env.cr.dbname)
params.set_param('xas_as_ai_agent.model', 'test-primary')
params.set_param('xas_as_ai_agent.auto_fallback', 'True')
catalog = env['xas.ai.provider.model'].with_context(active_test=False)
catalog.search([('xas_fallback_allowed', '=', True)]).write({'xas_fallback_allowed': False})
first = catalog.create({'name': 'test-fallback-first', 'xas_chat_confirmed': True,
    'xas_fallback_allowed': True, 'xas_fallback_sequence': 1})
second = catalog.create({'name': 'test-fallback-second', 'xas_chat_confirmed': True,
    'xas_fallback_allowed': True, 'xas_fallback_sequence': 2})
catalog.create({'name': 'test-not-authorized', 'xas_chat_confirmed': True, 'xas_fallback_sequence': 0 + 3})
agent = env['xas.ai.agent']
scopes = []


def fresh():
    key = 'test-not-a-real-key-' + uuid.uuid4().hex
    params.set_param('xas_as_ai_agent.groq_api_key', key)
    scopes.append(provider_limits.key_scope(key))


def response(status=200, headers=None, code='rate_limit_exceeded', answer='OK'):
    data = ({'choices': [{'message': {'content': answer}}],
        'usage': {'prompt_tokens': 11, 'completion_tokens': 3}} if status == 200 else
        {'error': {'code': code, 'message': 'Please try again in 60s.'}})
    return SimpleNamespace(status_code=status, headers=headers or {}, json=lambda: data)


try:
    fresh()
    with patch.object(provider_limits.requests, 'post', side_effect=[response(429), response()]) as post:
        assert agent._complete('PRIVADO_NO_GUARDAR', 'PREGUNTA_NO_GUARDAR', json_mode=True) == 'OK'
        assert [call.kwargs['json']['model'] for call in post.call_args_list] == ['test-primary', first.name]
        assert params.get_param('xas_as_ai_agent.model') == 'test-primary'
    # El principal sigue en espera; no gastar una petición comprobándolo de nuevo.
    with patch.object(provider_limits.requests, 'post', return_value=response()) as post:
        agent._complete('p', 'q')
        assert post.call_count == 1 and post.call_args.kwargs['json']['model'] == first.name
    fresh()
    with patch.object(provider_limits.requests, 'post', return_value=response(429)) as post:
        try:
            agent._complete('p', 'q')
            raise AssertionError('Se ignoró la cuota')
        except ProviderError as error:
            assert error.kind == 'quota'
        assert post.call_count == 3
    # Sin autorización global no hay cambios automáticos.
    fresh()
    params.set_param('xas_as_ai_agent.auto_fallback', 'False')
    with patch.object(provider_limits.requests, 'post', return_value=response(429)) as post:
        try:
            agent._complete('p', 'q')
        except ProviderError:
            pass
        assert post.call_count == 1
    params.set_param('xas_as_ai_agent.auto_fallback', 'True')
    # Un 413 no es desconexión ni cuota: se reduce evidencia una sola vez.
    fresh()
    evidence = json.dumps({'question': 'PREGUNTA_COMPLETA', 'references': [
        {'id': n, 'title': 'Fuente aprobada', 'content': 'á datos ' * 2000} for n in range(8)]}, ensure_ascii=False)
    with patch.object(provider_limits.requests, 'post', side_effect=[response(413), response()]) as post:
        assert agent._complete('Conserva instrucciones', evidence) == 'OK'
        assert post.call_count == 2
        payloads = [call.kwargs['json'] for call in post.call_args_list]
        assert all(item['model'] == 'test-primary' for item in payloads)
        first_text, retry_text = [item['messages'][1]['content'] for item in payloads]
        assert len(retry_text.encode()) < len(first_text.encode()) < len(evidence.encode())
        assert json.loads(retry_text)['question'] == 'PREGUNTA_COMPLETA'
        assert [item['id'] for item in json.loads(retry_text)['references']] == list(range(8))
    fresh()
    with patch.object(provider_limits.requests, 'post', return_value=response(413)) as post:
        try:
            agent._complete('Conserva instrucciones', evidence)
            raise AssertionError('Se ignoró el tamaño')
        except ProviderError as error:
            assert error.kind == 'size' and 'tamaño' in str(error)
        assert post.call_count == 2
    fresh()
    with patch.object(provider_limits.requests, 'post', return_value=response(413)) as post:
        try:
            agent._complete('Instrucciones', 'Pregunta sin extractos')
        except ProviderError as error:
            assert error.kind == 'size'
        assert post.call_count == 1
    for status, code in ((401, 'invalid_api_key'), (403, 'model_permission_blocked'),
                         (400, 'invalid_request'), (429, 'organization_quota_exceeded'),
                         (402, 'insufficient_quota')):
        fresh()
        with patch.object(provider_limits.requests, 'post', return_value=response(status, code=code)) as post:
            try:
                agent._complete('p', 'q')
                raise AssertionError('Se ignoró un error del proveedor')
            except ProviderError:
                pass
            assert post.call_count == 1, 'No rotar modelos ante permisos, configuración o cuota global'
    # Una lectura persiste incluso si se revierte la petición solicitante.
    fresh()
    scope = scopes[-1]
    try:
        with env.cr.savepoint():
            with patch.object(provider_limits.requests, 'post', return_value=response(headers={
                'x-ratelimit-limit-requests': '1000', 'x-ratelimit-remaining-requests': '990',
                'x-ratelimit-limit-tokens': '8000', 'x-ratelimit-remaining-tokens': '7600'})):
                agent._complete('PRIVADO_NO_GUARDAR', 'PREGUNTA_NO_GUARDAR')
            raise RuntimeError('Reversión de la petición de prueba')
    except RuntimeError:
        pass
    with env.registry.cursor() as cursor:
        independent = api.Environment(cursor, SUPERUSER_ID, {})
        events = independent['xas.ai.provider.event'].search([('xas_key_scope', '=', scope)])
        assert len(events) == 1 and events.xas_input_tokens == 11 and events.xas_output_tokens == 3
        assert events.xas_snapshot['requests_limit'] == 1000
        assert 'PRIVADO_NO_GUARDAR' not in json.dumps(events.read(['xas_snapshot', 'xas_model']))
        try:
            events.write({'xas_status': 200})
            raise AssertionError('Historial modificable')
        except AccessError:
            pass
    settings = env['res.config.settings'].new({})
    rendered = settings._provider_dashboard_html()
    assert 'Disponibles: 990' in rendered and '11 entrada' in rendered and 'CDMX' in rendered
    assert '1%' in rendered and 'xas_quota_gauge' in rendered
    assert 'progress-bar' not in rendered
    assert 'Tokens por minuto' in rendered
    sanitized = str(settings.xas_ai_provider_dashboard)
    assert 'xas_gauge_value' in sanitized and 'rotate(-88.2deg)' in sanitized
    assert 'No informado' in rendered and 'PRIVADO_NO_GUARDAR' not in rendered
    print('PROVIDER_LIMITS_FALLBACK_SCOPE_PRIVACY_AND_PERSISTENT_METRICS_OK')
    print('PROVIDER_413_BOUNDED_REDUCTION_SAME_MODEL_OK')
finally:
    # Sólo telemetría de claves ficticias creadas por esta prueba dentro del clon.
    with env.registry.cursor() as cursor:
        cursor.execute('DELETE FROM xas_ai_provider_event WHERE xas_key_scope=ANY(%s)', (scopes,))
        cursor.commit()
    env.cr.rollback()
