# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import file_open
import base64
import csv
import io
import hashlib
import re
import unicodedata

from ..hooks import _configure_mexican_company_defaults, _configure_mxn_currency

# Para agregar un giro: crear data/catalogos/<clave>.csv y registrarlo aquí.
CATALOGS = [
    ('abarrotes', 'Tienda de abarrotes'),
    ('miscelanea', 'Tienda miscelánea'),
    ('ferreteria', 'Ferretería'),
    ('papeleria_merceria', 'Papelería y mercería'),
    ('refaccionaria', 'Refaccionaria automotriz'),
    ('ropa', 'Ropa'),
]


class InitialConfigWizard(models.TransientModel):
    _name = 'initial.config.wizard'
    _description = 'Asistente de Configuración Inicial'

    # Paso 1: Información general
    company_name = fields.Char('Nombre de la Empresa')
    currency_id = fields.Many2one(
        'res.currency',
        'Moneda Principal',
        default=lambda self: self._default_mxn_currency(),
        domain=[('name', '=', 'MXN')],
        required=True,
    )

    # Paso 2: Carga de archivos
    clientes_file = fields.Binary('Archivo de Clientes (Excel/CSV)')
    clientes_filename = fields.Char('Nombre del archivo')

    productos_file = fields.Binary('Archivo de Productos (Excel/CSV)')
    productos_filename = fields.Char('Nombre del archivo')

    proveedores_file = fields.Binary('Archivo de Proveedores (Excel/CSV)')
    proveedores_filename = fields.Char('Nombre del archivo')

    clientes_result = fields.Char('Resultado de clientes', readonly=True)
    productos_result = fields.Char('Resultado de productos', readonly=True)
    proveedores_result = fields.Char('Resultado de proveedores', readonly=True)
    xas_import_preview = fields.Char('Confirmación de importación', readonly=True)
    xas_preview_step = fields.Integer('Paso preparado', readonly=True)
    xas_preview_digest = fields.Char('Identificador del archivo preparado', readonly=True)

    # Paso 3: catálogo precargado por giro
    productos_origen = fields.Selection(
        [('catalogo', 'Usar catálogo de mi giro'), ('archivo', 'Subir mi archivo')],
        'Origen de los productos', default='archivo', required=True)
    giro = fields.Selection(CATALOGS, 'Giro del negocio')
    catalog_line_ids = fields.One2many('initial.config.catalog.line', 'wizard_id', 'Productos')
    xas_catalog_only = fields.Boolean('Solo catálogo')

    # Control de estado
    config_done = fields.Boolean('Configuración Completada', default=False)
    current_step = fields.Integer('Paso Actual', default=1)

    _CONFIG_DONE_PARAM = 'xas_tu_erp_base.config_inicial_done'
    _CONFIG_DISMISSED_PARAM = 'xas_tu_erp_base.config_inicial_dismissed'

    @api.model
    def _default_mxn_currency(self):
        return self.env['res.currency'].with_context(active_test=False).search(
            [('name', '=', 'MXN')],
            limit=1,
        )

    @api.model
    def _dismiss_initial_config(self):
        self.env['ir.config_parameter'].sudo().set_param(
            self._CONFIG_DISMISSED_PARAM,
            True,
        )
        config_group = self.env.ref(
            'xas_tu_erp_base.group_initial_config',
            raise_if_not_found=False,
        )
        if config_group:
            config_group.sudo().write({'user_ids': [(5, 0, 0)]})

        # El menú raíz puede conservarse en el caché del cliente aunque el grupo
        # ya haya sido retirado. Desactivarlo evita que Odoo restaure su acción.
        # Se oculta únicamente el asistente inicial. El menú de Configuración
        # debe permanecer disponible para acciones posteriores, como solicitar soporte.
        for xml_id in ('xas_tu_erp_base.menu_config_wizard',):
            menu = self.env.ref(xml_id, raise_if_not_found=False)
            if menu:
                menu.sudo().write({'active': False})

    # Método para verificar si ya se completó la configuración
    @api.model
    def check_config_done(self):
        config = self.env['ir.config_parameter'].sudo()
        done = config.get_param(self._CONFIG_DONE_PARAM, False)
        dismissed = config.get_param(self._CONFIG_DISMISSED_PARAM, False)
        return str(done).lower() in ('true', '1', 'yes') or str(dismissed).lower() in (
            'true', '1', 'yes'
        )

    @api.model
    def _normalize_header(self, value):
        value = unicodedata.normalize('NFKD', str(value or ''))
        value = ''.join(character for character in value if not unicodedata.combining(character))
        return re.sub(r'[^a-z0-9]+', '_', value.casefold()).strip('_')

    @api.onchange('giro')
    def _onchange_giro(self):
        commands = [fields.Command.clear()]
        if self.giro:
            path = 'xas_tu_erp_base/data/catalogos/%s.csv' % self.giro
            with file_open(path, 'r') as handle:
                for row in csv.DictReader(io.StringIO(handle.read().lstrip('\ufeff'))):
                    commands.append(fields.Command.create({
                        'name': row['Nombre'],
                        'reference': row['Referencia'],
                        'category': row['Categoría'],
                        'tax_rate': float(row['IVA']),
                        'price': float(row.get('Precio') or 0),
                        'cost': float(row.get('Costo') or 0),
                        'supplier': row.get('Proveedor'),
                        'unit': row.get('Unidad'),
                        'barcode': row.get('CodigoBarras'),
                    }))
        self.catalog_line_ids = commands

    def _uses_catalog(self):
        return self.current_step == 3 and self.productos_origen == 'catalogo'

    def _catalog_digest(self):
        refs = ','.join(sorted(self.catalog_line_ids.filtered('selected').mapped('reference')))
        return hashlib.sha256(('%s|%s' % (self.giro, refs)).encode()).hexdigest()

    def _catalog_tax(self, rate, use):
        tax = self.env['account.tax'].search([
            ('company_id', '=', self.env.company.id),
            ('type_tax_use', '=', use),
            ('amount_type', '=', 'percent'),
            ('amount', '=', rate),
        ], limit=1)
        if not tax:
            raise UserError(_('No existe un impuesto del %(rate)s%% (%(use)s). Revisa la configuración contable.',
                              rate=rate, use=_('ventas') if use == 'sale' else _('compras')))
        return tax

    def _catalog_image(self, reference):
        """Imagen data/catalogos/img/<giro>/<referencia>.(jpg|png|webp), o False."""
        for ext in ('jpg', 'png', 'webp'):
            path = 'xas_tu_erp_base/data/catalogos/img/%s/%s.%s' % (self.giro, reference, ext)
            try:
                with file_open(path, 'rb') as handle:
                    return base64.b64encode(handle.read())
            except FileNotFoundError:
                continue
        return False

    def _catalog_supplier(self, name):
        Partner = self.env['res.partner']
        partner = Partner.search([('name', '=', name)], limit=1)
        return partner or Partner.create({
            'name': name, 'is_company': True, 'supplier_rank': 1,
            'country_id': self.env.ref('base.mx').id,
        })

    def _import_catalog(self):
        lines = self.catalog_line_ids.filtered('selected')
        Product = self.env['product.template'].with_context(active_test=False)
        # Los productos existentes se omiten para no pisar precios ya capturados.
        products = Product.search([('default_code', 'in', lines.mapped('reference'))])
        existing = set(products.mapped('default_code'))
        # A los ya cargados solo se les completa la imagen que les falte.
        for product in products.filtered(lambda p: not p.image_1920):
            image = self._catalog_image(product.default_code)
            if image:
                product.image_1920 = image
        categories, pos_categories, taxes, values = {}, {}, {}, []
        suppliers = {}
        used_barcodes = set(self.env['product.product'].with_context(active_test=False).search(
            [('barcode', 'in', [b for b in lines.mapped('barcode') if b])]).mapped('barcode'))
        for line in lines:
            if line.reference in existing:
                continue
            name = line.category
            if name not in categories:
                Category, PosCategory = self.env['product.category'], self.env['pos.category']
                categories[name] = (Category.search([('name', '=', name)], limit=1)
                                    or Category.create({'name': name}))
                pos_categories[name] = (PosCategory.search([('name', '=', name)], limit=1)
                                        or PosCategory.create({'name': name}))
            if line.tax_rate not in taxes:
                taxes[line.tax_rate] = (self._catalog_tax(line.tax_rate, 'sale'),
                                        self._catalog_tax(line.tax_rate, 'purchase'))
            sale_tax, purchase_tax = taxes[line.tax_rate]
            sellers, barcode = [], False
            if line.supplier:
                if line.supplier not in suppliers:
                    suppliers[line.supplier] = self._catalog_supplier(line.supplier)
                sellers = [fields.Command.create({
                    'partner_id': suppliers[line.supplier].id,
                    'price': line.cost,
                    'currency_id': self.env.ref('base.MXN').id,
                })]
            if line.barcode and line.barcode not in used_barcodes:
                barcode = line.barcode
                used_barcodes.add(barcode)
            uom = self.env.ref('uom.product_uom_kgm' if line.unit == 'kg' else 'uom.product_uom_unit')
            values.append({
                'seller_ids': sellers,
                'barcode': barcode,
                'uom_id': uom.id,
                'name': line.name,
                'default_code': line.reference,
                'image_1920': self._catalog_image(line.reference),
                'type': 'consu',
                'is_storable': True,
                'sale_ok': True,
                'purchase_ok': True,
                'available_in_pos': True,
                'list_price': line.price,
                'standard_price': line.cost,
                'categ_id': categories[name].id,
                'pos_categ_ids': [fields.Command.set(pos_categories[name].ids)],
                'taxes_id': [fields.Command.set(sale_tax.ids)],
                'supplier_taxes_id': [fields.Command.set(purchase_tax.ids)],
            })
        Product.create(values)
        return len(values), len(lines) - len(values)

    @api.model
    def action_open_catalog(self):
        """Abre solo la carga por giro (acceso desde el dashboard)."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Solo un administrador puede cargar el catálogo.'))
        wizard = self.create({
            'current_step': 3, 'productos_origen': 'catalogo', 'xas_catalog_only': True})
        action = wizard._reopen_wizard()
        action.update({'name': _('Cargar catálogo por giro'), 'views': [(False, 'form')]})
        return action

    @api.onchange('clientes_file', 'productos_file', 'proveedores_file',
                  'productos_origen', 'giro', 'catalog_line_ids')
    def _onchange_import_file(self):
        self.xas_import_preview = False
        self.xas_preview_step = 0
        self.xas_preview_digest = False

    def _selected_import_file(self):
        self.ensure_one()
        return {
            2: (self.clientes_file, self.clientes_filename, 'clientes'),
            3: (self.productos_file, self.productos_filename, 'productos'),
            4: (self.proveedores_file, self.proveedores_filename, 'proveedores'),
        }.get(self.current_step, (False, False, False))

    def _validate_template(self, headers, kind):
        expected = {
            'clientes': ('nombre', 'correo_electronico', 'telefono', 'direccion', 'ciudad', 'codigo_postal', 'rfc'),
            'productos': ('nombre', 'referencia', 'codigo_de_barras', 'categoria', 'precio', 'costo'),
            'proveedores': ('nombre', 'correo_electronico', 'telefono', 'direccion', 'ciudad', 'codigo_postal', 'rfc'),
        }[kind]
        if len(headers) != len(expected) or set(headers) != set(expected):
            raise UserError(_(
                'Las columnas no corresponden a la plantilla de %(kind)s. '
                'Descarga y llena la plantilla correcta desde este paso. '
                'Campos requeridos: %(fields)s.',
                kind=kind, fields=', '.join(name.replace('_', ' ').capitalize() for name in expected),
            ))

    def _read_rows(self, file_value, filename, kind=None):
        """Lee la primera hoja de XLSX o un CSV y devuelve diccionarios normalizados."""
        content = base64.b64decode(file_value or b'')
        extension = (filename or '').rsplit('.', 1)[-1].lower()
        if extension == 'xlsx':
            try:
                from openpyxl import load_workbook  # noqa: PLC0415
            except ImportError as error:
                raise UserError(_('El servidor no tiene disponible el lector de archivos XLSX.')) from error
            worksheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
            raw_rows = list(worksheet.iter_rows(values_only=True))
        elif extension == 'csv':
            try:
                text = content.decode('utf-8-sig')
            except UnicodeDecodeError:
                text = content.decode('latin-1')
            sample = text[:4096]
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
            except csv.Error:
                dialect = csv.excel
            raw_rows = list(csv.reader(io.StringIO(text), dialect))
        else:
            raise UserError(_('El archivo debe tener extensión .xlsx o .csv.'))
        if not raw_rows:
            raise UserError(_('El archivo está vacío.'))
        headers = [self._normalize_header(value) for value in raw_rows[0]]
        if not any(headers):
            raise UserError(_('La primera fila debe contener los encabezados.'))
        if kind:
            self._validate_template(headers, kind)
        rows = []
        for row_number, raw_row in enumerate(raw_rows[1:], start=2):
            values = {
                header: raw_row[index] if index < len(raw_row) else False
                for index, header in enumerate(headers) if header
            }
            if any(value not in (None, '') for value in values.values()):
                rows.append((row_number, values))
        return rows

    def _prepare_import_preview(self):
        self.ensure_one()
        if self._uses_catalog():
            count = len(self.catalog_line_ids.filtered('selected'))
            if not count:
                raise UserError(_('Elige un giro y al menos un producto.'))
            self.write({
                'xas_preview_step': self.current_step,
                'xas_preview_digest': self._catalog_digest(),
                'xas_import_preview': _('Se cargarán %s productos del catálogo. ¿Confirmas?', count),
            })
            return True
        file_value, filename, kind = self._selected_import_file()
        if not file_value:
            return False
        rows = self._read_rows(file_value, filename, kind)
        if not rows:
            raise UserError(_('El archivo no contiene registros para importar.'))
        digest = hashlib.sha256(base64.b64decode(file_value)).hexdigest()
        self.write({
            'xas_preview_step': self.current_step,
            'xas_preview_digest': digest,
            'xas_import_preview': _('Se cargarán %(count)s %(kind)s desde “%(filename)s”. ¿Confirmas la importación?',
                                    count=len(rows), kind=kind, filename=filename),
        })
        return True

    @api.model
    def _row_value(self, row, *aliases):
        for alias in aliases:
            value = row.get(alias)
            if value not in (None, ''):
                return str(value).strip()
        return ''

    @api.model
    def _number_value(self, value, label, row_number):
        if value in (None, ''):
            return 0.0
        normalized = str(value).strip().replace(' ', '')
        if ',' in normalized and '.' not in normalized:
            normalized = normalized.replace(',', '.')
        else:
            normalized = normalized.replace(',', '')
        try:
            return float(normalized)
        except ValueError as error:
            raise UserError(_('Fila %(row)s: “%(label)s” debe ser un número.', row=row_number, label=label)) from error

    def _import_partners(self, file_value, filename, partner_kind):
        rows = self._read_rows(file_value, filename, 'clientes' if partner_kind == 'customer' else 'proveedores')
        Partner = self.env['res.partner'].with_context(active_test=False)
        created = updated = 0
        for row_number, row in rows:
            name = self._row_value(row, 'nombre', 'name', 'razon_social')
            if not name:
                raise UserError(_('Fila %s: el campo Nombre es obligatorio.') % row_number)
            email = self._row_value(row, 'correo', 'email', 'correo_electronico')
            vat = self._row_value(row, 'rfc', 'vat', 'identificacion_fiscal')
            domain = [('vat', '=ilike', vat)] if vat else []
            if not domain and email:
                domain = [('email', '=ilike', email)]
            partner = Partner.search(domain, limit=1) if domain else Partner.browse()
            optional_values = {
                'email': email,
                # Odoo 19 unifica el teléfono: se aceptan también encabezados antiguos.
                'phone': self._row_value(row, 'telefono', 'phone', 'movil', 'celular', 'mobile'),
                'street': self._row_value(row, 'direccion', 'calle', 'street'),
                'city': self._row_value(row, 'ciudad', 'city'),
                'zip': self._row_value(row, 'codigo_postal', 'cp', 'zip'),
                'vat': vat,
            }
            values = {
                'name': name,
                'company_type': 'company',
                'is_company': True,
                **{field: value for field, value in optional_values.items() if value},
            }
            rank_field = 'customer_rank' if partner_kind == 'customer' else 'supplier_rank'
            values[rank_field] = max(partner[rank_field], 1) if partner else 1
            if partner:
                partner.write(values)
                updated += 1
            else:
                Partner.create(values)
                created += 1
        return created, updated

    def _import_products(self):
        rows = self._read_rows(self.productos_file, self.productos_filename, 'productos')
        Product = self.env['product.template'].with_context(active_test=False)
        Category = self.env['product.category']
        created = updated = 0
        for row_number, row in rows:
            name = self._row_value(row, 'nombre', 'name', 'producto')
            if not name:
                raise UserError(_('Fila %s: el campo Nombre es obligatorio.') % row_number)
            reference = self._row_value(row, 'referencia', 'referencia_interna', 'default_code')
            barcode = self._row_value(row, 'codigo_de_barras', 'codigo_barras', 'barcode')
            domain = [('default_code', '=', reference)] if reference else []
            if not domain and barcode:
                domain = [('barcode', '=', barcode)]
            product = Product.search(domain, limit=1) if domain else Product.browse()
            category_name = self._row_value(row, 'categoria', 'category')
            category = Category.search([('complete_name', '=ilike', category_name)], limit=1) if category_name else Category.browse()
            if category_name and not category:
                category = Category.create({'name': category_name})
            price = self._row_value(row, 'precio', 'precio_venta', 'list_price')
            cost = self._row_value(row, 'costo', 'coste', 'standard_price')
            values = {
                'name': name,
                'type': 'consu',
                'is_storable': True,
                'sale_ok': True,
                'purchase_ok': True,
            }
            if reference:
                values['default_code'] = reference
            if barcode:
                values['barcode'] = barcode
            if price:
                values['list_price'] = self._number_value(price, 'Precio', row_number)
            if cost:
                values['standard_price'] = self._number_value(cost, 'Costo', row_number)
            if category:
                values['categ_id'] = category.id
            if product:
                product.write(values)
                updated += 1
            else:
                Product.create(values)
                created += 1
        return created, updated

    def _process_step_file(self):
        self.ensure_one()
        if self.current_step == 2 and self.clientes_file:
            created, updated = self._import_partners(
                self.clientes_file, self.clientes_filename, 'customer'
            )
            self.clientes_result = _('Clientes: %(created)s creados y %(updated)s actualizados.', created=created, updated=updated)
        elif self.current_step == 3 and self.productos_file:
            created, updated = self._import_products()
            self.productos_result = _('Productos: %(created)s creados y %(updated)s actualizados.', created=created, updated=updated)
        elif self.current_step == 4 and self.proveedores_file:
            created, updated = self._import_partners(
                self.proveedores_file, self.proveedores_filename, 'supplier'
            )
            self.proveedores_result = _('Proveedores: %(created)s creados y %(updated)s actualizados.', created=created, updated=updated)

    def action_next(self):
        if self._prepare_import_preview():
            return self._reopen_wizard()
        self.current_step += 1
        return self._reopen_wizard()

    def action_previous(self):
        self.write({'xas_import_preview': False, 'xas_preview_step': 0, 'xas_preview_digest': False})
        self.current_step -= 1
        return self._reopen_wizard()

    def action_finish(self):
        if self._prepare_import_preview():
            return self._reopen_wizard()
        return self._finish_configuration()

    def action_confirm_import(self):
        self.ensure_one()
        if self._uses_catalog():
            digest = self._catalog_digest()
        else:
            file_value, _filename, _kind = self._selected_import_file()
            digest = hashlib.sha256(base64.b64decode(file_value or b'')).hexdigest()
        if self.xas_preview_step != self.current_step or digest != self.xas_preview_digest:
            raise UserError(_('El archivo cambió después del resumen. Revísalo y vuelve a confirmar.'))
        if self._uses_catalog():
            created, skipped = self._import_catalog()
            self.productos_result = _('Productos: %(created)s creados y %(skipped)s omitidos.',
                                      created=created, skipped=skipped)
        else:
            self._process_step_file()
        self.write({'xas_import_preview': False, 'xas_preview_step': 0, 'xas_preview_digest': False})
        if self.xas_catalog_only:
            return {'type': 'ir.actions.act_window_close'}
        if self.current_step == 4:
            return self._finish_configuration()
        self.current_step += 1
        return self._reopen_wizard()

    def _finish_configuration(self):
        company = self.env.company
        _configure_mexican_company_defaults(self.env, existing=True)
        values = {}
        if self.company_name:
            values['name'] = self.company_name
        if values:
            company.sudo().write(values)
        _configure_mxn_currency(self.env)

        # Marcar configuración como completada
        self.env['ir.config_parameter'].sudo().set_param(
            self._CONFIG_DONE_PARAM,
            True
        )
        self._dismiss_initial_config()

        self.config_done = True
        return self._redirect_to_home()

    def action_cancel(self):
        self._dismiss_initial_config()
        return self._redirect_to_home()

    def action_dismiss(self):
        """Marca el asistente como atendido al cerrarlo desde la X o con Esc."""
        self._dismiss_initial_config()
        return True

    def _redirect_to_home(self):
        """Salir del modal sin permitir que el cliente restaure el asistente."""
        home_action = self.env['ir.actions.client'].sudo().search(
            [('tag', '=', 'home_dashboard')],
            limit=1,
        )
        if home_action:
            return home_action.read()[0]
        return {'type': 'ir.actions.act_window_close'}

    def _reopen_wizard(self):
        return {
            'name': _('Configuración inicial de TU ERP'),
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
