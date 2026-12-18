"""Proceso efímero: Chromium real, origen único, RPC de escritura bloqueados.

Entrada por stdin (token nunca en argv/log); salida JSON sin valores de campos.
"""
import json
import sys
import traceback
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout
from tour_browser_policy import allow_request, selector_kind


def probe(data):
    evidence, blocked = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, chromium_sandbox=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000},
            service_workers='block', accept_downloads=False, locale='es-MX')

        def intercept(route):
            request = route.request
            if allow_request(request.url, request.method, request.post_data,
                             data['origin'], data['login_url']):
                route.continue_()
            else:
                # No registrar URLs con tokens, cuerpos, cookies ni información del cliente.
                blocked.append({'method': request.method, 'path':
                    urlsplit(request.url).path[:160] if request.url.startswith(data['origin'] + '/') else 'external'})
                route.abort('blockedbyclient')

        context.route('**/*', intercept)
        context.route_web_socket('**/*', lambda socket: socket.close())
        page = context.new_page()
        page.set_default_timeout(12000)
        stage = 'login'
        landing_status = None
        try:
            # Consumir sólo el enlace de acceso, sin renderizar el Home intermedio.
            # Así no compiten sus peticiones de sesión con la activación del modo de prueba.
            login = context.request.get(data['login_url'], max_redirects=0)
            if login.status not in (302, 303) or login.headers.get('location') not in ('/web', '/odoo'):
                raise ValueError('No se pudo iniciar la sesión temporal del revisor.')
            stage = 'landing'
            landing = page.goto(data['origin'] + '/tu-erp/tour-validation', wait_until='domcontentloaded')
            landing_status = landing.status if landing else None
            stage = 'validation_session'
            page.locator('html[data-xas-tour-validation="%s"]' % data['database']).wait_for(timeout=30000)
            for index, step in enumerate(data['steps'], 1):
                stage = 'step_%s' % index
                kind = selector_kind(step['trigger'])
                if step['trigger'].startswith('.modern_sidebar_item'):
                    # No esperar silencio de red: el cliente mantiene sondeos periódicos.
                    # El propio Home confirma cuándo sus manejadores están enlazados.
                    page.locator(step['trigger'] + '[data-nav-bound="1"]').wait_for(state='visible')
                locator = page.locator(step['trigger']).filter(visible=True)
                locator.first.wait_for(state='visible')
                if locator.count() != 1:
                    raise ValueError('El selector no identifica un único control visible.')
                if not locator.is_enabled():
                    raise ValueError('El control está deshabilitado para el revisor.')
                model = None
                if kind == 'field':
                    model = locator.evaluate('(element) => element.closest("[data-xas-model]")?.dataset.xasModel || null')
                    if not model or model != step.get('xas_target_model'):
                        raise ValueError('Modelo real del formulario: %s; modelo propuesto: %s.' %
                                         (model or 'no identificado', step.get('xas_target_model')))
                    # Inspección real de visibilidad/modelo. Jamás rellenar ni guardar.
                    locator.scroll_into_view_if_needed()
                else:
                    if step['run'] != 'click':
                        raise ValueError('La navegación requiere click.')
                    locator.click()
                    # La siguiente comprobación espera su control; no se omiten pasos.
                evidence.append({'step': index, 'selector': step['trigger'],
                    'visible': True, 'model': model, 'check': 'inspeccionado' if kind == 'field' else 'navegado'})
            return {'ok': True, 'evidence': evidence, 'blocked_requests': len(blocked),
                    'browser_version': browser.version, 'viewport': '1440x1000', 'locale': 'es-MX'}
        except (BrowserTimeout, ValueError) as error:
            # El detalle de Playwright puede contener URL/token; no serializarlo.
            message = str(error) if isinstance(error, ValueError) else 'No apareció un control visible dentro del tiempo permitido.'
            return {'ok': False, 'evidence': evidence, 'failed_step': len(evidence) + 1,
                'error': message, 'blocked_requests': len(blocked),
                'stage': stage, 'blocked_paths': blocked[:25],
                'landing_status': landing_status, 'page_title': page.title()[:100],
                'page_path': urlsplit(page.url).path,
                'session_marker': page.locator('html').get_attribute('data-xas-tour-validation'),
                'browser_version': browser.version,
                'visible_menu_selectors': page.locator('[data-menu-xmlid]:visible').evaluate_all(
                    '(items) => items.slice(0, 25).map(e => e.getAttribute("data-menu-xmlid"))'),
                'visible_field_controls': page.locator('.o_form_view .o_field_widget[name]:visible').evaluate_all(
                    '(items) => items.slice(0, 40).map(e => ({name: e.getAttribute("name"), '
                    'owner_model: e.closest("[data-xas-model]")?.dataset.xasModel || null}))')}
        finally:
            context.close()
            browser.close()


if __name__ == '__main__':
    try:
        result = probe(json.load(sys.stdin))
    except Exception as error:
        result = {'ok': False, 'evidence': [], 'error': 'El navegador no pudo iniciar o completar la comprobación.',
                  'diagnostic_type': type(error).__name__,
                  'diagnostic_lines': [frame.lineno for frame in traceback.extract_tb(error.__traceback__)
                                       if frame.filename == __file__]}
    print(json.dumps(result, ensure_ascii=False))
