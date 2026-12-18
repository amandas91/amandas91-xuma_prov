"""Envía el disparo manual del actualizador al trabajador de Odoo."""

# El disparo manual del cron de entregas programa su ejecución en segundo plano.
# El navegador recibe la respuesta antes de que pueda reiniciarse el servicio.
from odoo import _, models
from odoo.exceptions import UserError


class XasIrCron(models.Model):
    _inherit = 'ir.cron'

    def method_direct_trigger(self):
        """Programa la descarga de Shield sin detener el proceso que atiende el botón."""
        shield_cron = self.env.ref(
            'xas_as_shield_license.xas_cron_download_release', raise_if_not_found=False)
        selected = self & shield_cron if shield_cron else self.browse()
        if not selected:
            return super().method_direct_trigger()

        selected.check_access_rights('write')
        selected.check_access_rule('write')
        if not selected.active:
            raise UserError(_('Activa la acción planificada de AS Shield antes de ejecutarla.'))

        # El disparo se guarda en PostgreSQL y Odoo notifica al trabajador al confirmar.
        # Así el navegador puede recibir la respuesta antes de que el actualizador reinicie HTTP.
        selected._trigger()
        others = self - selected
        if others:
            super(XasIrCron, others).method_direct_trigger()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Actualización SFTP programada'),
                'message': _('El planificador ejecutará la revisión en segundo plano.'),
                'type': 'info',
            },
        }
