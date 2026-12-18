# Mantiene el catálogo de desarrollos que se puede asociar a los proyectos.
# El nombre técnico identifica el módulo en Odoo y en las referencias del catálogo.

from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class XasShieldDevelopment(models.Model):
    _name = 'xas.as.shield.development'
    _description = 'Catálogo de desarrollos'
    _inherit = ['mail.thread']
    _order = 'xas_code'

    xas_project_id = fields.Many2one('xas.as.shield.project', string='Proyecto', ondelete='restrict')
    xas_code = fields.Char('Identificador', required=True, tracking=True)
    xas_name = fields.Char('Nombre', required=True, tracking=True)
    xas_description = fields.Text('Descripción', required=True)
    xas_documentation = fields.Text('Documentación interna')
    xas_repository_url = fields.Char('Repositorio original', tracking=True)
    xas_delivery = fields.Selection(
        [('sale', 'Venta'), ('rental', 'Renta')], string='Tipo de entrega',
        required=True, default='rental', tracking=True,
    )
    xas_paid = fields.Boolean('Pago completo confirmado', tracking=True)
    xas_accepted = fields.Boolean('Entrega aceptada', tracking=True)
    xas_source_eligible = fields.Boolean('Original elegible para entrega', compute='_xas_compute_source_eligible')
    active = fields.Boolean('Activo', default=True, tracking=True)

    _rec_name = 'xas_name'
    _xas_code_unique = models.Constraint('UNIQUE(xas_code)', 'El identificador ya existe.')

    @api.depends('active', 'xas_delivery', 'xas_paid', 'xas_accepted')
    def _xas_compute_source_eligible(self):
        # La ficha indica elegibilidad interna. Nunca publica ni entrega código.
        """Determina si la ficha cumple los requisitos internos de entrega del código fuente."""
        for xas_record in self:
            xas_record.xas_source_eligible = (
                xas_record.active and xas_record.xas_delivery == 'sale'
                and xas_record.xas_paid and xas_record.xas_accepted
            )

    @api.constrains('xas_repository_url')
    def _xas_check_repository_url(self):
        # El enlace se abre en el navegador. ADMIN no descarga ni ejecuta el repositorio.
        """Comprueba el formato del enlace al repositorio original."""
        for xas_record in self:
            if not xas_record.xas_repository_url:
                continue
            try:
                xas_url = urlsplit(xas_record.xas_repository_url or '')
                xas_valid = xas_url.scheme == 'https' and xas_url.hostname and not (
                    xas_url.username or xas_url.password or xas_url.query or xas_url.fragment
                )
            except ValueError:
                xas_valid = False
            if not xas_valid:
                raise ValidationError(_('Usa un enlace HTTPS al repositorio, sin credenciales ni parámetros.'))

    @api.model
    def xas_register_mla_modules(self, modules):
        # El bot solo da de alta módulos. Una sincronización no edita fichas,
        # incluso cuando un administrador decidió archivar alguna.
        """Da de alta en el catálogo los módulos nuevos que reporta MLA."""
        if not self.env.user.has_group('xas_as_shield_license_server.xas_group_catalog_sync'):
            from odoo.exceptions import AccessError
            raise AccessError(_('Se requiere el permiso de sincronización del catálogo.'))
        if not isinstance(modules, list) or len(modules) > 1000:
            raise ValidationError(_('Lote de módulos inválido.'))
        xas_existing = set(self.with_context(active_test=False).search([]).mapped('xas_code'))
        # La integración existente sigue recibiendo la rama development de MLA.
        xas_project = self.env.ref('xas_as_shield_license_server.xas_project_mla')
        xas_values = []
        for xas_item in modules:
            xas_name = xas_item['module']
            if not isinstance(xas_name, str) or not xas_name.isascii() or not xas_name.isidentifier():
                raise ValidationError(_('Nombre técnico de módulo inválido.'))
            xas_code = 'mla:' + xas_name
            if xas_code in xas_existing:
                continue
            xas_values.append(dict(
                xas_code=xas_code,
                xas_project_id=xas_project.id,
                xas_name=xas_item['name'][:200],
                xas_description=xas_item['description'][:12000],
                xas_documentation=_('Rama: development\nManifiesto: %s\nCommit detectado: %s',
                                    xas_item['manifest'][:500], xas_item['revision'][:40]),
                xas_repository_url='https://github.com/analytica-space/MLA',
            ))
            xas_existing.add(xas_code)
        # Evita suscripciones y mensajes por cada alta de un inventario inicial.
        return len(self.with_context(tracking_disable=True).create(xas_values))
