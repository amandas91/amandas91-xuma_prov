# El proyecto agrupa los registros del producto. Su código identifica el producto
# en las licencias, en la política del cliente y en el directorio de entregas.

import re
from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class XasShieldProject(models.Model):
    _name = 'xas.as.shield.project'
    _description = 'Proyecto de entregas protegidas'
    _rec_name = 'xas_name'
    _order = 'xas_name'

    xas_name = fields.Char('Proyecto', required=True)
    xas_code = fields.Char('Código de producto', required=True, copy=False,
                           help='Identificador permanente que comparten la licencia y los paquetes.')
    xas_repository_url = fields.Char('Repositorio original', required=True)
    xas_branch = fields.Char('Rama de origen', required=True, default='development')
    active = fields.Boolean('Activo', default=True)

    _xas_code_unique = models.Constraint('UNIQUE(xas_code)', 'El código de producto ya existe.')

    @api.constrains('xas_code', 'xas_repository_url', 'xas_branch')
    def _xas_check_source(self):
        """Valida el repositorio, la rama y el código del proyecto."""
        # Valida por separado el código, la dirección del repositorio y la rama.
        for xas_record in self:
            if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,99}', xas_record.xas_code or ''):
                raise ValidationError(_('Usa minúsculas, números, guiones y guiones bajos en el código.'))
            try:
                xas_url = urlsplit(xas_record.xas_repository_url)
                xas_valid = xas_url.scheme == 'https' and xas_url.hostname and not (
                    xas_url.username or xas_url.password or xas_url.query or xas_url.fragment
                )
            except ValueError:
                xas_valid = False
            if not xas_valid or not xas_record.xas_branch.strip():
                raise ValidationError(_('Indica un repositorio HTTPS sin credenciales y una rama válida.'))

    def write(self, vals):
        # Cambiar el código dejaría entregas anteriores fuera de la licencia.
        """Mantiene estable el código de producto para las licencias y entregas del proyecto."""
        if 'xas_code' in vals and any(r.xas_code != vals['xas_code'] for r in self):
            raise ValidationError(_('El código de producto es permanente. Crea otro proyecto si necesitas otro código.'))
        return super().write(vals)

    @api.model
    def _xas_link_mla(self):
        # Vincula registros existentes sin regenerar claves ni tocar su autorización.
        """Vincula el proyecto MLA con licencias y fichas importadas anteriormente."""
        xas_project = self.env.ref('xas_as_shield_license_server.xas_project_mla')
        self.env['xas.as.shield.license.contract'].search([
            ('xas_product', '=', 'mla'), ('xas_project_id', '=', False),
        ]).with_context(tracking_disable=True).write({'xas_project_id': xas_project.id})
        self.env['xas.as.shield.development'].with_context(active_test=False).search([
            ('xas_code', '=like', 'mla:%'), ('xas_project_id', '=', False),
        ]).with_context(tracking_disable=True).write({'xas_project_id': xas_project.id})
