# -*- coding: utf-8 -*-

from markupsafe import escape

from odoo import http
from odoo.http import request


class TuErpServiceBlockController(http.Controller):

    @http.route('/xas/service-blocked', type='http', auth='none', readonly=True)
    def service_blocked(self, **kwargs):
        params = request.env['ir.config_parameter'].sudo()
        reason = escape(params.get_param(
            'xas_tu_erp_base.service_block_reason',
            'El acceso a esta instancia se encuentra suspendido.',
        ))
        html = f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Acceso suspendido</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ margin:0; min-height:100vh; display:grid; place-items:center; padding:24px;
      font-family:Arial,sans-serif; color:#18212b;
      background:radial-gradient(circle at top right,#2bd4c9 0%,#0e6f73 34%,#0b1d2a 65%,#050814 100%); }}
    .card {{ width:min(620px,100%); background:#fff; border-radius:20px; padding:44px;
      text-align:center; box-shadow:0 24px 70px rgba(0,0,0,.28); }}
    .icon {{ width:92px; height:92px; margin:0 auto 22px; display:grid; place-items:center;
      border-radius:50%; background:#fee2e2; color:#b91c1c; font-size:44px; }}
    h1 {{ margin:0 0 14px; font-size:34px; }}
    p {{ margin:0 0 24px; color:#5b6470; font-size:18px; line-height:1.6; }}
    .reason {{ padding:16px; margin-bottom:26px; background:#fff7ed; border-left:4px solid #f97316;
      border-radius:8px; color:#7c2d12; text-align:left; }}
    a {{ display:inline-block; padding:13px 24px; border-radius:28px; color:#fff; text-decoration:none;
      font-weight:bold; background:linear-gradient(135deg,#0b1d2a,#0fa3a3,#42e2b8); }}
  </style>
</head>
<body>
  <main class="card">
    <div class="icon">&#128274;</div>
    <h1>Acceso suspendido</h1>
    <p>Esta instancia de TU ERP está bloqueada temporalmente. No es posible utilizarla hasta que el servicio sea reactivado.</p>
    <div class="reason"><strong>Motivo:</strong> {reason}</div>
    <a href="/web/session/logout">Cerrar sesión y volver al acceso</a>
  </main>
</body>
</html>"""
        return request.make_response(html, headers=[('Content-Type', 'text/html; charset=utf-8')])
