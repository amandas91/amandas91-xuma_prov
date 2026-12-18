# Odoo carga modelos y controladores al importar el addon. El hook prepara
# la identidad SFTP y programa el trabajador para después del commit.

import logging

from . import models

from . import controllers


_logger = logging.getLogger(__name__)


def xas_post_init_hook(env):
    """Prepara la llave SFTP durante la instalación del validador."""
    from .identity import xas_sftp_identity

    try:
        xas_sftp_identity()
    except (OSError, ValueError):
        _logger.warning('No se pudo preparar la llave SFTP. Se reintentará al validar la licencia.')

    # La instalación puede revertirse. Solo crea procesos del sistema cuando
    # PostgreSQL ya confirmó que la instalación del módulo terminó.
    from .worker import after_install
    env.cr.postcommit.add(after_install)
