"""Read-only progress of this invoice's durable central stamping request."""
from odoo import api, models, SUPERUSER_ID
from odoo.exceptions import AccessError
from odoo.modules.registry import Registry
from odoo.addons.xas_sw_cfdi.models.common import normalize_rfc


class InvoiceStampProgress(models.Model):
    _inherit = 'account.move'

    def xas_get_cfdi_progress(self):
        self.ensure_one()
        self.check_access('read')
        if self.env.user.share or self.company_id not in self.env.companies:
            raise AccessError('Seleccione una factura de una empresa autorizada.')
        if not (self.env.user.has_group('account.group_account_invoice') or self.env.user.has_group('base.group_system')):
            raise AccessError('Se requieren permisos de facturación.')
        params = self.env['ir.config_parameter'].sudo()
        if params.get_param('xas_sw_cfdi.enabled', 'False') != 'True' or not self.company_id.vat:
            return {'revision': '', 'message': ''}
        central_db = params.get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        with Registry(central_db).cursor() as cursor:
            central = api.Environment(cursor, SUPERUSER_ID, {})
            central['xas.sw.broker']._check_database(self.env.cr.dbname)
            environment = 'test' if params.get_param('xas_sw_cfdi.demo_mode', 'False') == 'True' else central['xas.sw.broker']._environment()
            wallet = central['xas.sw.wallet'].search([
                ('xas_database', '=', self.env.cr.dbname),
                ('xas_rfc', '=', normalize_rfc(self.company_id.vat)),
                ('xas_environment', '=', environment)], limit=1)
            job = central['xas.sw.stamp'].search([
                ('xas_wallet_id', '=', wallet.id), ('xas_key', '=', 'account.move:%s' % self.id)], limit=1) if wallet else central['xas.sw.stamp']
            if not job:
                return {'revision': '', 'message': ''}
            credit = job.xas_credit_use_id if 'xas_credit_use_id' in job._fields else False
            state = job.xas_state
            if state == 'done':
                message = 'Timbrado confirmado. Actualizando la factura y su consumo.'
            elif job.xas_rejection_confirmed:
                message = 'El proveedor rechazó la solicitud. Actualizando el resultado y la devolución de la reserva.'
            elif state == 'uncertain':
                message = 'El resultado está pendiente de verificación. La reserva se conserva hasta confirmar qué ocurrió.'
            else:
                message = 'Reserva registrada. Estamos esperando la respuesta del servicio de timbrado.'
            return {'revision': '%s:%s:%s:%s:%s:%s:%s' % (job.id, state, bool(job.xas_rejection_confirmed), credit.state if credit else '', job.xas_uuid or '', job.write_date, credit.write_date if credit else ''), 'message': message}
