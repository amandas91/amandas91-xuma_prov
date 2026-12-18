"""Pantalla de activación que mantiene bloqueadas las aplicaciones de Odoo."""

# Atiende la activación y el estado del cliente. Las consultas al servidor de
# licencias salen del Odoo cliente y las respuestas firmadas se verifican localmente.
import hashlib
import json
import secrets
import time
from html import escape
from urllib.parse import urlencode, urlsplit

import requests
from odoo import http
from odoo.exceptions import AccessDenied, UserError
from odoo.http import request
from odoo.addons.web.controllers.utils import ensure_db
from werkzeug.wrappers import Response
from ..identity import xas_identity
from ..protocol import XasLeaseError, xas_b64, xas_canonical, xas_verify
from ..models.license import xas_catalog
from ..models.xas_access import xas_check_database


def _xas_check_credentials(env, policy, license_id, activation_key):
    """Comprueba las credenciales en ADMIN sin modificar la configuración local."""
    from ..guard import xas_verify_integrity
    xas_verify_integrity(env, policy)
    product = policy['xas_product']
    url = policy['xas_server_url'].rstrip('/')
    if urlsplit(url).scheme != 'https':
        raise UserError('La validación de credenciales requiere un servidor HTTPS.')
    db_uuid = env['ir.config_parameter'].sudo().get_param('database.uuid')
    if not db_uuid:
        raise UserError('La base no tiene un identificador para validar la licencia.')
    database_id = hashlib.sha256((db_uuid + '\x00' + env.cr.dbname).encode()).hexdigest()
    nonce = secrets.token_urlsafe(24)
    now = int(time.time())
    try:
        private, identity = xas_identity()
        data = dict(identity, xas_version=2, xas_request_at=now, xas_nonce=nonce,
                    xas_product=product, xas_database_id=database_id,
                    xas_license_id=license_id, xas_activation_key=activation_key)
        data['xas_installation_signature'] = xas_b64(private.sign(xas_canonical(data)))
        with requests.post(url + '/xas-as-shield/v1/xas_lease', json=data,
                           timeout=(3, 5), allow_redirects=False, stream=True) as response:
            if response.status_code == 401:
                raise UserError('No se encontró ninguna licencia para este producto que coincida con el identificador y la clave.')
            if response.status_code != 200:
                raise ValueError('Respuesta HTTP inesperada')
            content = response.raw.read(16385, decode_content=True)
            if len(content) > 16384:
                raise ValueError('Respuesta demasiado grande')
        # Una respuesta firmada puede corresponder a una instalación aún pendiente.
        xas_verify(json.loads(content), policy['xas_public_key'], database_id, product, license_id,
                   xas_nonce=nonce, xas_now=now, xas_installation_id=identity['xas_installation_id'])
    except (requests.RequestException, ValueError, OSError, XasLeaseError) as error:
        raise UserError('No se pudo comprobar la licencia con el servidor central. Intenta de nuevo.') from error


class XasActivation(http.Controller):
    @http.route('/xas-shield/status', type='json', auth='user', methods=['POST'])
    def xas_status(self):
        """Informa a la sesión web si la base todavía puede acceder a sus aplicaciones."""
        # Reutiliza el mismo control de base que protege las peticiones de Odoo.
        try:
            xas_check_database(request.env)
        except UserError:
            return {'xas_authorized': False}
        return {'xas_authorized': True}

    @http.route('/xas-shield/exit', type='http', auth='none', methods=['GET'], sitemap=False)
    def xas_exit(self, **xas_values):
        # Al cerrar la sesión, también borra la base seleccionada para volver al selector.
        """Cierra la sesión y vuelve al gestor de bases de datos."""
        request.session.logout(keep_db=False)
        return request.redirect('/web/database/manager', code=303)

    @http.route('/xas-shield/activation', type='http', auth='none', methods=['GET', 'POST'], csrf=True, sitemap=False)
    def xas_activation(self, **xas_values):
        """Presenta la pantalla de activación y procesa la validación solicitada por el administrador."""
        # Selecciona la base antes de consultar quién puede configurar su licencia.
        ensure_db()
        if request.session.uid:
            request.update_env(user=request.session.uid)
        xas_message = ''
        xas_authorized = False
        xas_admin = bool(request.session.uid and request.env['res.users'].browse(request.session.uid).has_group('base.group_system'))
        if request.httprequest.method == 'POST':
            try:
                if xas_values.get('xas_action') == 'login':
                    request.session.authenticate(request.db, xas_values.get('xas_login', ''), xas_values.get('xas_password', ''))
                    return request.redirect('/xas-shield/activation', code=303)
                # La sesión puede iniciar con credenciales de Odoo. Solo el administrador configura la licencia.
                if not xas_admin:
                    raise AccessDenied()
                xas_catalogue = xas_catalog()
                xas_product = xas_values.get('xas_product')
                if xas_product not in xas_catalogue:
                    raise UserError('Selecciona un producto del paquete instalado.')
                xas_client = request.env['xas.as.shield.license.client'].sudo().search([('xas_product', '=', xas_product)], limit=1)
                # Validar una licencia guardada nunca escribe credenciales del formulario.
                xas_action = xas_values.get('xas_action')
                if xas_action in ('configure', 'replace'):
                    if xas_action == 'configure' and xas_client:
                        raise UserError('Este producto ya tiene una licencia configurada. Usa Validar autorización.')
                    if xas_action == 'replace' and not xas_client:
                        raise UserError('Configura primero la licencia del producto.')
                    xas_id = xas_values.get('xas_license_id', '').strip()
                    xas_key = xas_values.get('xas_activation_key', '').strip()
                    if not xas_id or not xas_key:
                        raise UserError('Completa el identificador y la clave de activación.')
                    # Solo la acción explícita de reemplazo puede escribir un registro existente.
                    _xas_check_credentials(request.env, xas_catalogue[xas_product], xas_id, xas_key)
                    credentials = {'xas_license_id': xas_id, 'xas_activation_key': xas_key}
                    if xas_action == 'replace':
                        xas_client.write(credentials)
                    else:
                        xas_client = request.env['xas.as.shield.license.client'].sudo().create(
                            dict(credentials, xas_product=xas_product))
                    # El validador lee la configuración desde otra transacción.
                    request.env.cr.commit()
                elif xas_action != 'validate' or not xas_client:
                    raise UserError('Configura la licencia del producto antes de validar.')
                xas_client.xas_action_validate()
                xas_check_database(request.env)
                return request.redirect('/web', code=303)
            except AccessDenied:
                xas_message = 'Acceso de activación rechazado. Usa una cuenta administradora válida.'
            except UserError as xas_error:
                xas_message = str(xas_error)
        try:
            xas_check_database(request.env)
            xas_authorized = True
        except UserError as xas_error:
            if not xas_message:
                xas_message = str(xas_error)
        xas_token = escape(request.csrf_token(), quote=True)
        xas_hidden = '<input type="hidden" name="csrf_token" value="' + xas_token + '">'
        if xas_admin:
            # Separa los productos configurados de los que necesitan su primera licencia.
            xas_products = list(xas_catalog())
            xas_saved = set(request.env['xas.as.shield.license.client'].sudo().search(
                [('xas_product', 'in', xas_products)]).mapped('xas_product'))
            xas_configured = [name for name in xas_products if name in xas_saved]
            xas_form = ''
            for xas_action, xas_label, xas_options in (
                ('validate', 'Validar autorización', xas_configured),
                ('configure', 'Configurar licencia', [name for name in xas_products if name not in xas_saved]),
                ('replace', 'Guardar credenciales nuevas', xas_configured),
            ):
                if not xas_options:
                    continue
                xas_select_id = 'xas_product_' + xas_action
                if xas_action == 'replace':
                    xas_open = ' open' if xas_values.get('xas_action') == 'replace' else ''
                    xas_form += (
                        '<details' + xas_open + '><summary>Cambiar credenciales</summary>'
                        '<p>Introduce el identificador y la clave de activación de la licencia nueva.</p>'
                    )
                xas_form += (
                    '<form method="post" action="/xas-shield/activation">' + xas_hidden
                    + '<label for="' + xas_select_id + '">Producto</label>'
                    + '<select id="' + xas_select_id + '" name="xas_product">'
                    + ''.join('<option value="' + escape(name, quote=True) + '">'
                              + escape(name) + '</option>' for name in xas_options)
                    + '</select>'
                )
                if xas_action in ('configure', 'replace'):
                    xas_id_field = 'xas_license_id_' + xas_action
                    xas_key_field = 'xas_activation_key_' + xas_action
                    xas_form += (
                        f'<label for="{xas_id_field}">Identificador de licencia</label>'
                        f'<input id="{xas_id_field}" name="xas_license_id" autocomplete="off" required>'
                        f'<label for="{xas_key_field}">Clave de activación</label>'
                        f'<input id="{xas_key_field}" name="xas_activation_key" '
                        'type="password" autocomplete="new-password" required>'
                    )
                xas_form += ('<button type="submit" name="xas_action" value="' + xas_action
                             + '">' + xas_label + '</button></form>')
                if xas_action == 'replace':
                    xas_form += '</details>'
        else:
            xas_form = '<p>Solo un administrador puede configurar la licencia. Este acceso no abre las aplicaciones de Odoo.</p><form method="post" action="/xas-shield/activation">' + xas_hidden + '<label for="xas_login">Usuario administrador (obligatorio)</label><input id="xas_login" name="xas_login" autocomplete="username" required><label for="xas_password">Contraseña (obligatoria)</label><input id="xas_password" name="xas_password" type="password" autocomplete="current-password" required><button type="submit" name="xas_action" value="login">Administrar activación</button></form>'
        xas_title = 'Base autorizada' if xas_authorized else 'Esta base necesita autorización'
        xas_link = '<a class="enter" href="/web">Entrar a Odoo</a>' if xas_authorized else ''
        xas_notice = escape(xas_message or 'La instalación tiene un permiso vigente.')
        xas_tone = 'success' if xas_authorized and not xas_message else 'warning'
        xas_html = f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{xas_title} · AS Shield</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; min-height: 100vh; padding: clamp(16px, 5vw, 60px) 16px;
      font: 16px/1.55 system-ui, sans-serif; color: #242239;
      background: radial-gradient(ellipse at top, #e9e1fa, transparent 62%), #f7f6fa;
    }}
    main {{
      max-width: 540px; margin: auto; overflow: hidden; background: #fff;
      border: 1px solid #e4deee; border-radius: 22px; box-shadow: 0 20px 64px #2c17451c;
    }}
    header, section, footer {{ padding-inline: clamp(20px, 6vw, 38px); }}
    header {{ padding-block: 28px 23px; background: #29213e; color: white; }}
    header p {{ margin: 0 0 8px; color: #dcd0f2; font-weight: 650; }}
    h1 {{ margin: 0; font-size: clamp(24px, 5vw, 32px); line-height: 1.15; }}
    section {{ padding-block: 24px; }}
    label {{ display: block; margin: 14px 0 5px; font-size: .9rem; font-weight: 650; }}
    input, select, button {{
      width: 100%; min-height: 46px; padding: 10px 13px; font: inherit;
      border: 1px solid #81798f; border-radius: 9px; background: #fff; color: inherit;
    }}
    button, .enter {{
      display: block; margin-top: 16px; padding: 11px 14px; border: 0; border-radius: 9px;
      background: #594382; color: white; font-weight: 650; text-align: center;
      text-decoration: none; cursor: pointer;
    }}
    button:hover, .enter:hover {{ background: #463267; }}
    .notice {{ margin: 0 0 18px; padding: 12px 15px; border-radius: 9px; overflow-wrap: anywhere; }}
    .warning {{ background: #fff4df; color: #694713; }}
    .success {{ background: #e8f7ef; color: #23553a; }}
    details {{ margin-top: 22px; border-top: 1px solid #e4deee; padding-top: 14px; }}
    summary {{ cursor: pointer; color: #514071; font-weight: 650; }}
    details p {{ font-size: .92rem; color: #595369; }}
    footer {{ padding-block: 14px; border-top: 1px solid #e4deee; background: #faf9fc; }}
    footer a {{ color: #514071; }}
    :focus-visible {{ outline: 3px solid #316dc0; outline-offset: 3px; }}
  </style>
</head>
<body>
  <main>
    <header><p>AS Shield</p><h1>{xas_title}</h1></header>
    <section>
      <p class="notice {xas_tone}" role="status">{xas_notice}</p>
      {xas_link}
      {xas_form}
    </section>
    <footer><a href="/xas-shield/exit">Salir y elegir otra base</a></footer>
  </main>
</body>
</html>"""
        return Response(xas_html, status=200 if xas_authorized or xas_admin else 403, content_type='text/html; charset=utf-8', headers={'Cache-Control':'no-store','X-Frame-Options':'DENY','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})


class XasDayZeroEntry(http.Controller):
    @http.route('/xas-shield/day-zero', type='http', auth='user', methods=['GET'], sitemap=False)
    def day_zero(self, db=None, ticket=None, signature=None):
        """Abre el asistente local después de validar el enlace y la base."""
        if db != request.env.cr.dbname:
            raise AccessDenied()
        wizard = request.env['xas.shield.day.zero']._open_ticket(ticket, signature)
        return request.redirect('/web?' + urlencode({'db': db}) + '#' + urlencode({
            'model': wizard._name, 'id': wizard.id, 'view_type': 'form'}))
