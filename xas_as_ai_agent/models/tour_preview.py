# Coder: Giovany Villarreal (giv@analytica.space)
import hashlib
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode, urlsplit
from lxml import etree

from odoo import api, fields, models, Command, SUPERUSER_ID
from odoo.exceptions import AccessError, UserError
from odoo.modules.registry import Registry
from odoo.http import request
from .tour_selectors import HELP_SIDEBAR_MENUS, HELP_NEW_SELECTOR, check_navigation_selector


class TourPreview(models.Model):
    _inherit = 'web_tour.tour'

    def _check_sandbox_controls(self, preview, single_step=False):
        opened = set()
        for step in self.step_ids:
            check_navigation_selector(step.trigger)
            menus = re.findall(r'\[data-menu(?:-xmlid)?=[\"\x27]([^\"\x27]+)', step.trigger)
            for xmlid in menus:
                menu = preview.ref(xmlid, raise_if_not_found=False) if '.' in xmlid else False
                if not menu or menu._name != 'ir.ui.menu':
                    raise UserError('El paso «%s» señala un menú inexistente: %s. Corrige su selector.' %
                                    (step.content, xmlid))
                ancestry, parent = [], menu.parent_id
                while parent:
                    keys = parent.get_external_id()
                    key = keys.get(parent.id)
                    if key:
                        ancestry.insert(0, key)
                    parent = parent.parent_id
                required = ancestry[:2]
                if not single_step and required and any(key not in opened for key in required):
                    raise UserError('Antes de «%s», incluye abrir la aplicación y su sección: %s.' %
                                    (step.content, ' → '.join(required)))
                opened.add(xmlid)
            field_names = re.findall(r'\.o_field_widget\[name=[\"\x27]([^\"\x27]+)', step.trigger)
            for field_name in field_names:
                model = step.xas_target_model
                if not model or model not in preview or field_name not in preview[model]._fields:
                    raise UserError('Indica el modelo real del formulario en el paso «%s» y comprueba el campo %s.' %
                                    (step.content, field_name))
                view = preview[model].get_view(view_type='form')
                root = etree.fromstring(view['arch'].encode())
                nodes = root.xpath('//field[@name=$name]', name=field_name)
                if not nodes or all(node.get('invisible', '').strip() in ('1', 'True', 'true')
                                    for node in nodes):
                    raise UserError('El campo %s no es visible en el formulario de %s. No puede ser un paso del recorrido.' %
                                    (field_name, model))

    def action_preview_help_tour(self):
        return self._open_help_sandbox()

    def _open_help_sandbox(self, recording=False, review_draft=False):
        self.ensure_one()
        if self.id:
            self.check_access('read')
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo un administrador puede probar borradores.')
        if not self.name.startswith('xas_guided_draft_'):
            raise UserError('Esta opción corresponde a los recorridos de ayuda TU ERP.')
        if review_draft and (recording or not self.name.startswith('xas_guided_draft_review_')):
            raise UserError('La revisión manual requiere una copia independiente del borrador.')
        parameters = self.env['ir.config_parameter'].sudo()
        if self.env.cr.dbname != parameters.get_param('xas_tu_erp_base.admin_db', 'ADMIN_TU_ERP'):
            raise UserError('Abre el borrador desde la base administradora.')
        target = parameters.get_param('xas_as_ai_agent.tour_preview_database', '')
        if not re.fullmatch(r'xas-tour-preview(?:-[a-z0-9-]+)?', target):
            raise UserError('Configura primero una base aislada de pruebas para los recorridos.')
        self.env.cr.execute('SELECT 1 FROM pg_database WHERE datname=%s', (target,))
        if not self.env.cr.fetchone():
            raise UserError('La base de pruebas configurada no existe.')
        host = urlsplit(parameters.get_param('xas_as_ai_agent.tour_preview_url', ''))
        if (host.scheme != 'https' or host.hostname != target + '.analyticaspace.online'
                or host.username or host.password or host.port or host.query or host.fragment
                or host.path not in ('', '/')):
            raise UserError('La URL de pruebas no corresponde a la base aislada configurada.')
        steps = [{'trigger': s.trigger, 'content': s.content, 'run': s.run,
                  'tooltip_position': s.tooltip_position} for s in self.step_ids]
        if not recording:
            self._validate_help_steps(steps)
        with Registry(target).cursor() as cursor:
            preview = api.Environment(cursor, SUPERUSER_ID, {})
            if preview['ir.config_parameter'].get_param('xas_as_ai_agent.is_tour_sandbox') != 'True':
                raise AccessError('No se permite probar recorridos en bases productivas.')
            if preview['ir.cron'].search_count([('active', '=', True)]):
                raise UserError('Desactiva las tareas programadas en la base de pruebas.')
            if 'xas.tuerp.access.token' not in preview:
                raise UserError('La base de pruebas necesita la interfaz TU ERP.')
            if not recording and not review_draft:
                self._check_sandbox_controls(preview)
            # Nunca se modifican usuarios ni contraseñas de clientes; el revisor vive sólo en el sandbox.
            user = preview['res.users'].with_context(active_test=False).search([
                ('login', '=', 'xas-tour-reviewer')], limit=1)
            if not user or not user.active or user.share:
                raise UserError('Configura el usuario interno xas-tour-reviewer en la base aislada.')
            tour = preview['web_tour.tour'].search([('name', '=', self.name)], limit=1)
            values = {'name': self.name, 'xas_help_title': self.xas_help_title,
                'url': '/tu_erp', 'custom': True,
                'xas_recording_mode': recording,
                'xas_recording_single_step': bool(recording and self.xas_recording_single_step),
                'xas_recording_nonce': secrets.token_hex(16) if recording else False,
                'xas_recording_signature': self.xas_recording_signature if recording else False,
                'rainbow_man_message': 'Recorrido de prueba terminado. Regresa a administración para revisarlo.',
                'step_ids': [Command.clear()] + [Command.create(dict(step, sequence=i * 10,
                    xas_target_model=self.step_ids[i - 1].xas_target_model))
                    for i, step in enumerate(steps, 1)]}
            if tour:
                tour.write(values)
            else:
                tour = preview['web_tour.tour'].create(values)
            token = secrets.token_urlsafe(32)
            expiry = fields.Datetime.now() + timedelta(minutes=15)
            preview['xas.tuerp.access.token'].create({'xas_token_hash': hashlib.sha256(token.encode()).hexdigest(),
                'xas_user_id': user.id, 'xas_expires_at': expiry,
                'xas_support_expires_at': expiry, 'xas_requested_by': 'tour-preview:%s' % self.env.uid})
            cursor.commit()
        return {'type': 'ir.actions.act_url', 'target': 'new',
                'url': host.geturl().rstrip('/') + '/xas/access?' + urlencode({'token': token, 'preview_tour': self.name})}

    @api.model
    def consume(self, tourName):
        if isinstance(tourName, str) and tourName.startswith(('xas_guided_draft_', 'xas_help_')):
            return False  # No encadenar recorridos nativos ajenos a la consulta.
        return super().consume(tourName)


class PreviewTourStep(models.Model):
    _inherit = 'web_tour.tour.step'

    xas_target_model = fields.Char(string='Modelo del formulario',
        help='Nombre técnico del modelo en la base cliente, por ejemplo pos.payment.method.')


class PreviewKnowledge(models.Model):
    _inherit = 'xas.ai.source'

    def _validate_tour_candidate(self, steps):
        """Valida la propuesta sin crear recorridos ni datos dentro del sandbox."""
        self.ensure_one()
        catalogue = self._tour_ui_catalogue()
        allowed_menus = set(catalogue['sidebar_selectors'])
        allowed_menus.update(item['trigger'] for path in catalogue['navigation_paths']
                             for item in path['steps'])
        database = self.env['ir.config_parameter'].sudo().get_param(
            'xas_as_ai_agent.tour_preview_database')
        try:
            with Registry(database).cursor() as cursor:
                preview = api.Environment(cursor, SUPERUSER_ID, {})
                current_model, form_open = None, False
                for step in steps:
                    selector = step['trigger']
                    if selector in allowed_menus:
                        if step['run'] != 'click':
                            raise UserError('Los menús requieren una interacción de clic.')
                        xmlid = re.search(r'=["\x27]([^"\x27]+)', selector)[1]
                        menu = preview.ref(xmlid)
                        current_model = (menu.action.res_model if menu.action and
                            menu.action._name == 'ir.actions.act_window' else None)
                        form_open = False
                    elif selector in ('.o_list_button_add', '.o-kanban-button-new', HELP_NEW_SELECTOR):
                        if not current_model or step['run'] != 'click':
                            raise UserError('Antes de Nuevo, abre el listado del modelo correspondiente.')
                        for view_type in ('list', 'form'):
                            arch = preview[current_model].get_view(view_type=view_type)['arch']
                            if etree.fromstring(arch.encode()).get('create', '').lower() in ('0', 'false'):
                                raise UserError('La vista de %s no permite crear registros.' % current_model)
                        form_open = True
                    else:
                        field = re.fullmatch(r'\.o_form_view \.o_field_widget\[name="([a-zA-Z0-9_]+)"\]', selector)
                        if not field:
                            raise UserError('El selector no pertenece a los controles comprobables: %s.' % selector)
                        if not form_open or step.get('xas_target_model') != current_model:
                            raise UserError('Antes de indicar campos de %s, abre su listado y formulario con Nuevo.' %
                                            step.get('xas_target_model', 'ese modelo'))
                        if field[1] not in catalogue['models_visible_fields'].get(current_model, []):
                            raise UserError('El campo %s no está disponible en el catálogo del modelo.' % field[1])
                # new() mantiene todos los pasos en memoria: no escribe en ninguna base.
                candidate = self.env['web_tour.tour'].new({'name': 'xas_guided_draft_validation',
                    'step_ids': [Command.create(dict(step, sequence=i * 10))
                                 for i, step in enumerate(steps, 1)]})
                candidate._check_sandbox_controls(preview)
        except UserError as error:
            raise UserError('La propuesta no se puede aplicar en %s: %s '
                            'No se modificó el recorrido anterior. Revisa los pasos o vuelve a proponerlos.' %
                            (database, error)) from None

    def _tour_ui_catalogue(self):
        database = self.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.tour_preview_database', '')
        if not re.fullmatch(r'xas-tour-preview(?:-[a-z0-9-]+)?', database):
            raise UserError('Configura primero el ambiente aislado para proponer pasos con controles reales.')
        self.env.cr.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,))
        if not self.env.cr.fetchone():
            raise UserError('No existe el ambiente aislado de pruebas.')
        with Registry(database).cursor() as cursor:
            preview = api.Environment(cursor, SUPERUSER_ID, {})
            if preview['ir.config_parameter'].get_param('xas_as_ai_agent.is_tour_sandbox') != 'True':
                raise AccessError('El catálogo sólo se consulta en una base aislada de pruebas.')
            words = self.env['xas.ai.agent']._tokens(self.xas_question or self.name)
            focus = []
            for keywords, models_list in (
                ({'metodo', 'metodos'}, ['pos.payment.method']),
                ({'pos', 'caja'}, ['pos.config']),
                ({'factura', 'facturas', 'cfdi', 'timbrar'}, ['account.move']),
                ({'cliente', 'clientes', 'contacto', 'proveedor'}, ['res.partner']),
                ({'cotizacion', 'cotizaciones', 'venta', 'ventas'}, ['sale.order']),
                ({'compra', 'compras'}, ['purchase.order']),
                ({'producto', 'productos'}, ['product.template']),
                ({'inventario', 'transferencia'}, ['stock.picking'])):
                if words & keywords:
                    focus = models_list
                    break
            focus = focus or ['res.partner', 'sale.order', 'product.template']
            models_catalogue, fields_catalogue = {}, {}
            for model in focus:
                if model not in preview:
                    continue
                view = preview[model].get_view(view_type='form')
                tree = etree.fromstring(view['arch'].encode())
                names = [node.get('name') for node in tree.xpath('//field')
                         if node.get('invisible', '').strip() not in ('1', 'True', 'true')]
                # El límite alfabético dejaba fuera vat en formularios extensos.
                # Prioriza los campos fiscales reales antes de aplicar el presupuesto.
                priority = [name for name in ('vat', 'name', 'company_type', 'company_registry') if name in names] if model == 'res.partner' else []
                models_catalogue[model] = list(dict.fromkeys(priority + sorted(set(names))))[:60]
                fields_catalogue[model] = {}
                for name in models_catalogue[model]:
                    field = preview[model]._fields.get(name)
                    if not field:
                        continue
                    metadata = {'label': field.string, 'type': field.type, 'owner_model': model}
                    if model == 'res.partner' and name in ('vat', 'company_registry'):
                        metadata['semantic_hint'] = ('RFC / identificación fiscal en México.' if name == 'vat'
                            else 'Registro mercantil de la empresa; NO es el RFC. Para RFC utiliza vat.')
                    if field.type == 'selection':
                        metadata['choices'] = field._description_selection(preview)
                    if field.type in ('many2one', 'many2many', 'one2many'):
                        metadata['relation'] = field.comodel_name
                    fields_catalogue[model][name] = metadata
            xmlids = preview['ir.model.data'].search([('model', '=', 'ir.ui.menu'),
                ('module', 'in', ['point_of_sale', 'sale', 'purchase', 'account', 'stock', 'product'])])
            menus = {}
            for record in xmlids:
                menu = preview['ir.ui.menu'].browse(record.res_id).exists()
                if menu:
                    menus[menu.id] = (record.module + '.' + record.name, menu)
            paths = []
            for xmlid, menu in menus.values():
                if (not menu.action or menu.action._name != 'ir.actions.act_window'
                        or menu.action.res_model not in focus):
                    continue
                ancestors, node = [], menu
                while node and node.id in menus:
                    key, _record = menus[node.id]
                    ancestors.insert(0, key)
                    node = node.parent_id
                if not ancestors or ancestors[0] not in HELP_SIDEBAR_MENUS:
                    continue
                # Las agrupaciones bajo una sección son títulos, no botones del menú nativo.
                internal = ancestors[1:2] + ([ancestors[-1]] if len(ancestors) > 2 else [])
                paths.append({'destination': xmlid, 'steps': [
                    {'trigger': '.modern_sidebar_item[data-menu="%s"]' % ancestors[0],
                     'content': 'Abre la aplicación correspondiente.'}] + [
                    {'trigger': '[data-menu-xmlid="%s"]' % key,
                     'content': 'Abre este menú interno.'} for key in internal]})
            return {'models_visible_fields': models_catalogue,
                    'field_definitions': fields_catalogue,
                    'sidebar_selectors': ['.modern_sidebar_item[data-menu="%s"]' % key
                                          for key in sorted(HELP_SIDEBAR_MENUS)],
                    'navigation_paths': paths[:160],
                    'navigation_hint': 'Copia los selectores exactos. El lateral sólo tiene los cinco accesos '
                    'indicados; un menú interno necesita antes abrir la aplicación y su sección. '
                    'Nunca añadas #app ni conviertas un menú interno en un botón lateral.'}

    def action_approve_tour(self):
        self._check_tour_editor()
        database = self.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.tour_preview_database', '')
        if not re.fullmatch(r'xas-tour-preview(?:-[a-z0-9-]+)?', database):
            raise UserError('Configura y prueba el recorrido en el ambiente aislado antes de aprobarlo.')
        self.env.cr.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,))
        if not self.env.cr.fetchone():
            raise UserError('No existe el ambiente aislado de pruebas.')
        with Registry(database).cursor() as cursor:
            preview = api.Environment(cursor, SUPERUSER_ID, {})
            if preview['ir.config_parameter'].get_param('xas_as_ai_agent.is_tour_sandbox') != 'True':
                raise AccessError('La validación sólo está permitida contra una base de pruebas.')
            self.xas_tour_id._check_sandbox_controls(preview)
        return super().action_approve_tour()


class PreviewSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    xas_tour_preview_database = fields.Char(string='Base aislada de pruebas',
        config_parameter='xas_as_ai_agent.tour_preview_database')
    xas_tour_preview_url = fields.Char(string='URL de pruebas',
        config_parameter='xas_as_ai_agent.tour_preview_url')


class PreviewSession(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        result = super().session_info()
        result['xas_help_preview'] = False
        result['xas_help_recording'] = False
        result['xas_help_validation'] = False
        if (self.env.cr.dbname.startswith('xas-tour-preview')
                and self.env.user.login == 'xas-tour-reviewer'
                and self.env['ir.config_parameter'].sudo().get_param('xas_as_ai_agent.is_tour_sandbox') == 'True'):
            result['xas_help_preview'] = request.session.get('xas_help_preview') or False
            if request.session.get('xas_help_validation'):
                result['xas_help_validation'] = True
                result['current_tour'] = False
                result['xas_help_preview'] = False
                return result
            if result['xas_help_preview']:
                result['current_tour'] = False
                tour = self.env['web_tour.tour'].search([
                    ('name', '=', result['xas_help_preview']), ('xas_recording_mode', '=', True)], limit=1)
                if tour:
                    result['xas_help_recording'] = {'id': tour.id, 'title': tour.xas_help_title,
                                                   'single_step': tour.xas_recording_single_step,
                                                   'nonce': tour.xas_recording_nonce}
                    result['xas_help_preview'] = False
        return result
