"""Acceso central a la demo sin instalar componentes de cliente."""
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode
from odoo import api, fields, models, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError
from odoo.modules.registry import Registry
from .inventory import central_only

DEMO_DB = 'xas-tour-preview'


class DemoBroker(models.AbstractModel):
    _inherit = 'xas.sw.broker'

    def _open_demo(self, database, rfc=''):
        central_only(self.env)
        self._check_database(database)
        if not self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.test.token'):
            raise UserError('Administración debe configurar primero el token SW de pruebas.')
        self.env.cr.execute('SELECT 1 FROM pg_database WHERE datname=%s', (DEMO_DB,))
        if not self.env.cr.fetchone():
            raise UserError('La base aislada de pruebas no está disponible.')
        with Registry(DEMO_DB).cursor() as cr:
            demo = api.Environment(cr, SUPERUSER_ID, {})
            if (demo['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.is_tour_sandbox') != 'True'
                    or 'xas.sw.client' not in demo):
                raise AccessError('Configura el componente cliente SW en la base aislada de pruebas.')
            cr.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('sw-demo:' + database,))
            invoice = demo['account.move']._prepare_sw_demo_invoice(database)
            user = demo['res.users'].search([('login', '=', 'xas-tour-reviewer'), ('active', '=', True), ('share', '=', False)], limit=1)
            if not user or not user.has_group('account.group_account_invoice'):
                raise UserError('Configura el usuario revisor de la demo con permisos de facturación.')
            token = secrets.token_urlsafe(32)
            expiry = fields.Datetime.now() + timedelta(minutes=15)
            demo['xas.tuerp.access.token'].create({
                'xas_token_hash': hashlib.sha256(token.encode()).hexdigest(),
                'xas_user_id': user.id, 'xas_expires_at': expiry, 'xas_support_expires_at': expiry,
                'xas_requested_by': 'sw-demo:%s' % invoice.id})
            cr.commit()
        return {'type': 'ir.actions.act_url', 'target': 'new',
                'url': 'https://xas-tour-preview.analyticaspace.online/xas/access?' + urlencode({'token': token})}


class DemoSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    def action_sw_validate_own_csd(self):
        # Compatibilidad durante la migración de vistas antiguas. El método
        # real y su botón sólo pertenecen al módulo cliente.
        raise UserError('La validación del CSD corresponde a las bases con el módulo cliente SW instalado.')

    def action_sw_demo_test(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Se requieren permisos de administración.')
        central_only(self.env)
        return self.env['xas.sw.broker']._open_demo(self.env.cr.dbname)
