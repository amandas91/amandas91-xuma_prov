"""Control de instalación y desinstalación de módulos protegidos en Odoo 17."""

# Integra la activación con la navegación posterior a instalar un addon y
# protege al validador mientras siga siendo dependencia de módulos instalados.
from odoo import _, models
from odoo.exceptions import UserError


class XasIrModuleModule(models.Model):
    _inherit = 'ir.module.module'

    def next(self):
        """Al terminar de instalar, decide si abrir Odoo o pedir activación.

        Odoo llama next() sobre el registro recién cargado. Por eso funciona
        incluso cuando el validador no existía al pulsar Activar y se acaba de
        instalar como dependencia del módulo comercial. La falta de credenciales
        devuelve una navegación normal, en lugar de cancelar la instalación.
        """
        # Comprueba la licencia sobre el registro que Odoo acaba de cargar al instalar.
        from .xas_access import xas_check_database, xas_activation_path
        try:
            xas_check_database(self.env)
        except UserError:
            return {'type': 'ir.actions.act_url', 'target': 'self', 'url': xas_activation_path}
        return super().next()

    def _xas_check_validator_removal(self):
        """Evita retirar la dependencia de licencia mientras haya protegidos.

        Se reutiliza desde botones, cambios de estado y borrado para cubrir
        tanto la interfaz como las operaciones ORM; no basta ocultar un botón.
        """
        if 'xas_as_shield_license' not in self.mapped('name'):
            return
        # Busca módulos que aún necesitan el validador, incluso durante una actualización.
        xas_dependents = self.sudo().search([
            ('dependencies_id.name', '=', 'xas_as_shield_license'),
            ('state', 'in', ['installed', 'to install', 'to upgrade', 'to remove']),
        ])
        if xas_dependents:
            raise UserError(_(
                'El validador de licencias es obligatorio mientras existan módulos '
                'protegidos instalados. Desinstala primero esos módulos: %s',
                ', '.join(sorted(xas_dependents.mapped('name'))),
            ))

    def button_uninstall(self):
        """Comprueba dependencias antes de solicitar la desinstalación desde el formulario."""
        self._xas_check_validator_removal()
        return super().button_uninstall()

    def button_immediate_uninstall(self):
        """Comprueba dependencias antes de iniciar la desinstalación inmediata."""
        self._xas_check_validator_removal()
        return super().button_immediate_uninstall()

    def module_uninstall(self):
        """Protege la desinstalación iniciada por el proceso interno de Odoo."""
        self._xas_check_validator_removal()
        return super().module_uninstall()

    def write(self, vals):
        """Protege el validador cuando se intenta cambiar su estado a desinstalación."""
        if vals.get('state') in ('to remove', 'uninstalled', 'uninstallable'):
            self._xas_check_validator_removal()
        return super().write(vals)

    def unlink(self):
        """Evita borrar el registro del validador mientras haya módulos que lo necesiten."""
        self._xas_check_validator_removal()
        return super().unlink()
