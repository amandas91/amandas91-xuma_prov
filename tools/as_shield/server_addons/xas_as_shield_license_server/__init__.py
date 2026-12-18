# Odoo importa los modelos, el asistente y los controladores al cargar el addon.
# El hook de instalación prepara los datos iniciales del catálogo central.

from . import models, controllers, wizard

def xas_post_init_hook(env):
    """Completa la configuración inicial del administrador al instalar el módulo."""
    env['xas.as.shield.license.contract']._xas_signing_key()
