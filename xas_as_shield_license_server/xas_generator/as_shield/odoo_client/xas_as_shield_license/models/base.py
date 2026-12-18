"""También protege modelos declarativos y campos añadidos, aunque no tengan métodos propios."""

# Las extensiones de base revisan las operaciones ORM sobre modelos y campos
# aportados por addons protegidos, incluidos los modelos puramente declarativos.
from odoo import api, models
from ..guard import xas_ensure_authorized

class XasBase(models.AbstractModel):
    _inherit = 'base'

    def _xas_as_shield_guard_fields(self, xas_names=()):
        """Identifica los módulos protegidos que aportan el modelo o los campos usados."""
        xas_seen = set()
        # Recorre las clases que forman el modelo para localizar las políticas que añadió el generador.
        for cls in type(self).__mro__:
            xas_descriptor = cls.__dict__.get('_xas_as_shield_license_policy')
            if not xas_descriptor or xas_descriptor['xas_module'] in xas_seen:
                continue
            xas_module = xas_descriptor['xas_module']
            xas_own_model = xas_descriptor.get('xas_model_name') == self._name
            xas_has_field = any((xas_module in (getattr(self._fields.get(xas_name), '_modules', ()) or ()) for xas_name in xas_names))
            # Valida cada módulo una vez si aporta el modelo o uno de los campos utilizados.
            if xas_own_model or xas_has_field:
                xas_seen.add(xas_module)
                xas_ensure_authorized(self.env, xas_descriptor['xas_policy'], xas_module)

    def _fetch_query(self, query, fields):
        """Comprueba los campos solicitados antes de recuperar registros de la consulta."""
        self._xas_as_shield_guard_fields([xas_field.name for xas_field in fields])
        return super()._fetch_query(query, fields)

    def read(self, fields=None, load='_classic_read'):
        """Verifica el acceso a los campos antes de leer los registros en Odoo."""
        self._xas_as_shield_guard_fields(fields if fields is not None else self._fields)
        return super().read(fields=fields, load=load)

    def write(self, vals):
        """Comprueba los campos que se van a modificar antes de guardar."""
        self._xas_as_shield_guard_fields(vals)
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        """Comprueba los campos de todos los registros antes de crearlos."""
        self._xas_as_shield_guard_fields({xas_name for vals in vals_list for xas_name in vals})
        return super().create(vals_list)

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, access_rights_uid=None):
        """Obtiene los campos del dominio y comprueba su licencia antes de buscar."""
        xas_names = [xas_term[0].split('.')[0] for xas_term in domain if isinstance(xas_term, (tuple, list)) and xas_term and isinstance(xas_term[0], str)]
        self._xas_as_shield_guard_fields(xas_names)
        return super()._search(domain, offset=offset, limit=limit, order=order, access_rights_uid=access_rights_uid)
