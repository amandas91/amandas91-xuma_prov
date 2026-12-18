"""Control de acceso web y RPC por base de datos en los clientes de AS Shield."""

# Aplica la licencia en entradas web y RPC. Las rutas de activación y salida
# permiten recuperar el acceso cuando la base aún necesita autorización.
from urllib.parse import urlencode
from odoo import models
from odoo.exceptions import AccessDenied, UserError
from odoo.http import request
from .license import xas_catalog

xas_activation_path = '/xas-shield/activation'


def xas_check_database(xas_env):
    """Comprueba si la base usa módulos protegidos y aplica las políticas que le corresponden."""
    xas_policies = xas_catalog()
    # Recupera la política guardada de clientes antiguos sin catálogo en el paquete.
    if not xas_policies:
        xas_env.cr.execute("SELECT value FROM ir_config_parameter WHERE key LIKE 'xas_as_shield.xas_lease.%'")
        import json
        for xas_row in xas_env.cr.fetchall():
            xas_policy = json.loads(xas_row[0]).get('xas_policy')
            if xas_policy:
                xas_policies[xas_policy['xas_product']] = xas_policy
    for xas_policy in xas_policies.values():
        xas_env['xas.as.shield.license.client'].sudo()._xas_ensure(
            xas_policy, xas_policy.get('xas_probe_module', '*'), xas_access_check=True)


class XasResUsers(models.Model):
    _inherit = 'res.users'

    def _check_credentials(self, password, user_agent_env):
        """Valida la entrada del usuario y comprueba el acceso por licencia."""
        xas_result = super()._check_credentials(password, user_agent_env)
        # Solo el controlador de activación permite autenticar al administrador
        # mientras la base está bloqueada. El contexto RPC no concede ese acceso.
        if request and request.httprequest.path == xas_activation_path:
            return xas_result
        try:
            xas_check_database(self.env)
        except UserError as xas_error:
            raise AccessDenied('Esta base requiere autorización de licencia. Abre /xas-shield/activation.') from xas_error
        return xas_result


class XasIrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _dispatch(cls, endpoint):
        """Aplica la licencia de la base seleccionada antes de ejecutar la petición web o RPC."""
        xas_path = request.httprequest.path
        xas_database_navigation = request.httprequest.method == 'GET' and xas_path in ('/web/database/manager', '/web/database/selector')
        if not xas_database_navigation and xas_path != xas_activation_path and xas_path not in ('/xas-shield/status', '/xas-shield/exit', '/web/session/logout', '/web/session/destroy'):
            try:
                xas_check_database(request.env)
            except UserError as xas_error:
                if endpoint.routing.get('type') == 'json':
                    raise AccessDenied('Base sin autorización: ' + str(xas_error)) from xas_error
                return request.redirect(xas_activation_path + '?' + urlencode({'db': request.db}), code=303)
        return super()._dispatch(endpoint)
