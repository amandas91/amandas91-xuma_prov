"""Optional company logo copied from a customer database without modifying it."""
import logging
from odoo import api, fields, models, SUPERUSER_ID
from odoo.modules.registry import Registry
from .database_management import managed_database_exists

_logger = logging.getLogger(__name__)


class InstanceImage(models.Model):
    _inherit = 'xas.tuerp.customer.instance'

    instance_image = fields.Image('Imagen del negocio', max_width=512, max_height=512, copy=False,
                                  help='Se copia el logotipo personalizado de la empresa de tu base. También puedes subir una imagen manualmente; no se sobrescribirá automáticamente.')
    instance_image_manual = fields.Boolean('Imagen gestionada manualmente', default=False, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get('instance_logo_sync'):
            vals_list = [dict(vals, instance_image_manual=True) if 'instance_image' in vals else vals for vals in vals_list]
        records = super().create(vals_list)
        records._copy_missing_instance_images()
        return records

    def write(self, vals):
        if 'instance_image' in vals and not self.env.context.get('instance_logo_sync'):
            vals = dict(vals, instance_image_manual=True)
        result = super().write(vals)
        if vals.get('state') == 'active':
            self._copy_missing_instance_images()
        return result

    def _copy_missing_instance_images(self):
        copied = 0
        for instance in self.sudo().filtered(lambda r: r.active and r.state == 'active' and not r.instance_image and not r.instance_image_manual):
            try:
                if not managed_database_exists(self.env.cr, instance.xas_database_name):
                    continue
                with Registry(instance.xas_database_name).cursor() as cursor:
                    client = api.Environment(cursor, SUPERUSER_ID, {})
                    owner = client['res.users'].search([('login', '=', instance.xas_login)], limit=1)
                    company = owner.company_id if owner else client.ref('base.main_company', raise_if_not_found=False)
                    logo = company.logo if company and not company.uses_default_logo else False
                if logo:
                    # Recheck after the read: a manually uploaded logo takes precedence.
                    instance.invalidate_recordset(['instance_image', 'instance_image_manual'])
                    if not instance.instance_image and not instance.instance_image_manual:
                        instance.with_context(instance_logo_sync=True).write({'instance_image': logo})
                        copied += 1
            except Exception:
                _logger.exception('No se pudo copiar el logotipo de %s; se conserva la imagen actual.', instance.xas_database_name)
        return copied

    @api.model
    def _cron_copy_instance_images(self):
        return self.search([('active', '=', True), ('state', '=', 'active'), ('instance_image', '=', False), ('instance_image_manual', '=', False)])._copy_missing_instance_images()
