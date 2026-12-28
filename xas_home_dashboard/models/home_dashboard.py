# -*- coding: utf-8 -*-
import logging
from collections import defaultdict
from datetime import datetime, time, timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.tools.misc import formatLang

_logger = logging.getLogger(__name__)

_MONTHS = (
    '', 'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre',
)
_MONTHS_SHORT = (
    '', 'ENE', 'FEB', 'MAR', 'ABR', 'MAY', 'JUN',
    'JUL', 'AGO', 'SEP', 'OCT', 'NOV', 'DIC',
)
_WEEKDAYS = ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom')


class HomeDashboard(models.Model):
    """Modelo auxiliar del Dashboard de Inicio."""

    _name = 'home.dashboard'
    _description = 'Home Dashboard'

    xas_name = fields.Char(
        string='Nombre',
        compute='_compute_xas_name',
        store=False,
    )
    xas_user_id = fields.Many2one(
        'res.users',
        string='Usuario',
        default=lambda self: self.env.user,
        readonly=True,
    )
    xas_user_name = fields.Char(
        string='Nombre de Usuario',
        related='xas_user_id.name',
        readonly=True,
    )
    xas_user_email = fields.Char(
        string='Email',
        related='xas_user_id.email',
        readonly=True,
    )
    xas_user_phone = fields.Char(
        string='Teléfono',
        related='xas_user_id.phone',
        readonly=True,
    )
    xas_user_image = fields.Image(
        string='Foto',
        related='xas_user_id.image_1024',
        readonly=True,
    )
    xas_company_name = fields.Char(
        string='Empresa',
        related='xas_user_id.company_id.name',
        readonly=True,
    )

    @api.depends('xas_user_id')
    def _compute_xas_name(self):
        for record in self:
            record.xas_name = f'Dashboard de {record.xas_user_id.name}'

    @api.model
    def show_catalog_prompt(self):
        """Ofrecer el catálogo por giro solo a administradores sin productos."""
        return self.env.user.has_group('base.group_system') and not self.env[
            'product.template'].with_context(active_test=False).search_count(
            [('type', '=', 'consu'), ('sale_ok', '=', True)], limit=1)

    @api.model
    def get_home_kpis(self):
        """KPIs del mes en curso para las tarjetas del Home."""
        company = self.env.company
        currency = company.currency_id
        today = fields.Date.context_today(self)
        start_date = today.replace(day=1)
        date_start = fields.Datetime.to_string(datetime.combine(start_date, time.min))
        date_end = fields.Datetime.to_string(
            datetime.combine(today + timedelta(days=1), time.min)
        )

        sales_total = 0.0
        operations = 0
        if 'sale.report' in self.env.registry.models:
            try:
                sale_groups = self.env['sale.report']._read_group(
                    [
                        ('company_id', '=', company.id),
                        ('state', 'in', ('sale', 'done')),
                        ('date', '>=', date_start),
                        ('date', '<', date_end),
                        ('order_reference', '=like', 'sale.order,%'),
                    ],
                    groupby=['company_id'],
                    aggregates=['order_reference:count_distinct', 'price_total:sum'],
                )
                for _company, order_count, amount in sale_groups:
                    sales_total += amount or 0.0
                    operations += order_count or 0
            except AccessError:
                pass
            except Exception:
                pass

        try:
            pos_groups = self.env['pos.order']._read_group(
                [
                    ('company_id', '=', company.id),
                    ('state', 'in', ('paid', 'done', 'invoiced')),
                    ('date_order', '>=', date_start),
                    ('date_order', '<', date_end),
                ],
                groupby=['company_id'],
                aggregates=['__count', 'amount_total:sum'],
            )
            for _company, order_count, amount in pos_groups:
                sales_total += amount or 0.0
                operations += order_count or 0
        except AccessError:
            pass
        except Exception:
            pass

        invoices_total = 0.0
        invoices_count = 0
        try:
            invoices = self.env['account.move'].search(
                [
                    ('company_id', '=', company.id),
                    ('move_type', '=', 'out_invoice'),
                    ('state', '=', 'posted'),
                    ('invoice_date', '>=', start_date),
                    ('invoice_date', '<=', today),
                ],
            )
            invoices_total = sum(invoices.mapped('amount_total_signed'))
            invoices_count = len(invoices)
        except AccessError:
            pass
        except Exception:
            pass

        average_ticket = sales_total / operations if operations else 0.0

        return {
            'company': company.name,
            'currency': {
                'code': currency.name or 'MXN',
                'symbol': currency.symbol or '$',
                'position': currency.position or 'before',
                'decimal_places': currency.decimal_places,
            },
            'period': {
                'date_from': fields.Date.to_string(start_date),
                'date_to': fields.Date.to_string(today),
            },
            'sales_total': sales_total,
            'invoices_total': invoices_total,
            'invoices_count': invoices_count,
            'operations': operations,
            'average_ticket': average_ticket,
        }

    @api.model
    def get_sales_purchases_chart(self):
        """Ventas y compras de los últimos 7 días, incluido hoy."""
        company = self.env.company
        today = fields.Date.context_today(self)
        days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
        start = fields.Datetime.to_string(datetime.combine(days[0], time.min))
        end = fields.Datetime.to_string(datetime.combine(today + timedelta(days=1), time.min))
        sales = {day: 0.0 for day in days}
        purchases = {day: 0.0 for day in days}

        def bucket(record_date):
            if not record_date:
                return None
            if isinstance(record_date, str):
                record_date = fields.Datetime.to_datetime(record_date)
            return fields.Datetime.context_timestamp(self, record_date).date()

        try:
            orders = self.env['sale.order'].search([
                ('company_id', '=', company.id),
                ('state', 'in', ('sale', 'done')),
                ('date_order', '>=', start),
                ('date_order', '<', end),
            ])
            for order in orders:
                day = bucket(order.date_order)
                if day in sales:
                    sales[day] += order.amount_total or 0.0
        except AccessError:
            pass
        except Exception:
            _logger.exception('No se pudieron leer las ventas de la gráfica')

        if 'pos.order' in self.env:
            try:
                tickets = self.env['pos.order'].search([
                    ('company_id', '=', company.id),
                    ('state', 'in', ('paid', 'done', 'invoiced')),
                    ('date_order', '>=', start),
                    ('date_order', '<', end),
                ])
                for ticket in tickets:
                    day = bucket(ticket.date_order)
                    if day in sales:
                        sales[day] += ticket.amount_total or 0.0
            except AccessError:
                pass
            except Exception:
                _logger.exception('No se pudieron leer las ventas de punto de venta de la gráfica')

        try:
            buys = self.env['purchase.order'].search([
                ('company_id', '=', company.id),
                ('state', 'in', ('purchase', 'done')),
                ('date_order', '>=', start),
                ('date_order', '<', end),
            ])
            for buy in buys:
                day = bucket(buy.date_order)
                if day in purchases:
                    purchases[day] += buy.amount_total or 0.0
        except AccessError:
            pass
        except Exception:
            _logger.exception('No se pudieron leer las compras de la gráfica')

        sales_values = [sales[day] for day in days]
        purchase_values = [purchases[day] for day in days]
        sales_total = sum(sales_values)
        purchases_total = sum(purchase_values)
        return {
            'labels': ['Hoy' if day == today else _WEEKDAYS[day.weekday()] for day in days],
            'sales': sales_values,
            'purchases': purchase_values,
            'sales_total': sales_total,
            'purchases_total': purchases_total,
            'difference': sales_total - purchases_total,
        }

    @api.model
    def get_top_sellers(self):
        """Más vendidos de 30 días y cuántos días alcanza su stock."""
        company = self.env.company
        today = fields.Date.context_today(self)
        sales = self._sales_by_product(company, today - timedelta(days=30), today + timedelta(days=1))
        products = self._top_products(company, sales, limit=20)
        items = []
        for product in products:
            sold_qty = (sales.get(product.id) or {}).get('qty') or 0.0
            if sold_qty <= 0:
                continue
            daily = sold_qty / 30.0
            if product.is_storable:
                on_hand = product.qty_available or 0.0
                if on_hand <= 0:
                    days = 0.0
                    label = 'Agotado'
                    tone = 'out'
                elif daily <= 0:
                    days = 15.0
                    label = '15+ días'
                    tone = 'high'
                else:
                    days = on_hand / daily
                    if days >= 15:
                        label = '15+ días'
                        tone = 'high'
                    else:
                        rounded = max(int(round(days)), 1)
                        label = '1 día' if rounded == 1 else '%s días' % rounded
                        tone = 'low' if days < 3 else 'mid' if days < 8 else 'high'
                width = 6 if days <= 0 else int(min(100, max(14, (min(days, 15) / 15.0) * 100)))
            else:
                days = 0.0
                rounded_qty = int(round(sold_qty))
                label = '1 vendido' if rounded_qty == 1 else '%s vendidos' % rounded_qty
                tone = 'high'
                width = int(min(100, max(18, sold_qty)))
            items.append({
                'id': product.id,
                'name': product.display_name,
                'label': label,
                'tone': tone,
                'width': width,
            })
            if len(items) >= 5:
                break
        return {
            'items': items,
            'product_ids': products.ids,
        }

    @api.model
    def get_whats_happening(self):
        """Pendientes operativos del inicio: inventario, ventas, compras y caja."""
        company = self.env.company
        currency = company.currency_id
        today = fields.Date.context_today(self)
        sales_30 = self._sales_by_product(company, today - timedelta(days=30), today + timedelta(days=1))
        sales_7 = self._sales_by_product(company, today - timedelta(days=7), today + timedelta(days=1))
        sales_90 = self._sales_by_product(company, today - timedelta(days=90), today + timedelta(days=1))

        items = []
        builders = (
            lambda: self._alert_out_of_stock(company, currency, sales_30, sales_7),
            lambda: self._alert_coverage(company, sales_30),
            lambda: self._alert_reorder(company, currency),
            lambda: self._alert_to_invoice(company, currency, today),
            lambda: self._alert_late_purchases(company, currency, today),
            lambda: self._alert_below_cost(company, currency, sales_30),
            lambda: self._alert_dead_stock(company, currency, set(sales_90)),
            lambda: self._alert_open_sessions(company, currency, today),
        )
        for builder in builders:
            try:
                item = builder()
            except AccessError:
                item = None
            except Exception:
                _logger.exception('No se pudo armar un aviso del inicio')
                item = None
            if item:
                items.append(item)

        label = 'pendiente' if len(items) == 1 else 'pendientes'
        return {
            'eyebrow': 'HOY · %s %s' % (today.day, _MONTHS_SHORT[today.month]),
            'count': len(items),
            'meta': '%s %s · actualizado ahora' % (len(items), label),
            'items': items,
        }

    def _money(self, amount, currency):
        return formatLang(self.env, amount or 0.0, currency_obj=currency)

    def _action(self, name, model, domain=None, res_id=None):
        action = {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': model,
            'target': 'current',
        }
        if res_id:
            action.update({
                'res_id': res_id,
                'view_mode': 'form',
                'views': [[False, 'form']],
            })
        else:
            action.update({
                'view_mode': 'list,form',
                'views': [[False, 'list'], [False, 'form']],
                'domain': domain or [],
            })
        return action

    def _item(self, key, severity, icon, title, detail, metric, action_label, action,
              metric_tone='plain', action_style='ghost'):
        return {
            'key': key,
            'severity': severity,
            'icon': icon,
            'title': title,
            'detail': detail,
            'metric': metric,
            'metric_tone': metric_tone,
            'action_label': action_label,
            'action_style': action_style,
            'action': action,
        }

    def _join_names(self, names, limit=3):
        names = [name for name in names if name]
        if len(names) <= limit:
            return ', '.join(names)
        return '%s y %s más' % (', '.join(names[:limit]), len(names) - limit)

    def _day_phrase(self, days):
        if days < 1:
            return 'menos de 1 día'
        rounded = max(int(round(days)), 1)
        return '1 día' if rounded == 1 else '%s días' % rounded

    def _sales_by_product(self, company, date_from, date_to):
        """Cantidad y monto vendidos por producto entre dos fechas."""
        result = {}
        start = fields.Datetime.to_string(datetime.combine(date_from, time.min))
        end = fields.Datetime.to_string(datetime.combine(date_to, time.min))

        try:
            groups = self.env['sale.order.line']._read_group(
                [
                    ('company_id', '=', company.id),
                    ('state', 'in', ('sale', 'done')),
                    ('order_id.date_order', '>=', start),
                    ('order_id.date_order', '<', end),
                    ('display_type', '=', False),
                    ('product_id', '!=', False),
                    ('product_uom_qty', '>', 0),
                ],
                ['product_id'],
                ['product_uom_qty:sum', 'price_subtotal:sum'],
            )
            for product, qty, amount in groups:
                if not product:
                    continue
                bucket = result.setdefault(product.id, {'qty': 0.0, 'amount': 0.0, 'name': product.display_name})
                bucket['qty'] += qty or 0.0
                bucket['amount'] += amount or 0.0
        except AccessError:
            pass
        except Exception:
            _logger.exception('No se pudieron leer las ventas por producto')

        if 'pos.order.line' not in self.env:
            return result
        try:
            groups = self.env['pos.order.line']._read_group(
                [
                    ('company_id', '=', company.id),
                    ('order_id.state', 'in', ('paid', 'done', 'invoiced')),
                    ('order_id.date_order', '>=', start),
                    ('order_id.date_order', '<', end),
                    ('qty', '>', 0),
                ],
                ['product_id'],
                ['qty:sum', 'price_subtotal:sum'],
            )
            for product, qty, amount in groups:
                if not product:
                    continue
                bucket = result.setdefault(product.id, {'qty': 0.0, 'amount': 0.0, 'name': product.display_name})
                bucket['qty'] += qty or 0.0
                bucket['amount'] += amount or 0.0
                bucket['name'] = product.display_name
        except AccessError:
            pass
        except Exception:
            _logger.exception('No se pudieron leer las ventas de punto de venta')
        return result

    def _top_products(self, company, sales, limit=15):
        ranked = sorted(sales.items(), key=lambda item: item[1]['qty'], reverse=True)[:limit]
        if not ranked:
            return self.env['product.product']
        products = self.env['product.product'].with_company(company).browse([product_id for product_id, _sale in ranked])
        order = {product_id: index for index, (product_id, _sale) in enumerate(ranked)}
        return products.sorted(key=lambda product: order.get(product.id, 999))

    def _alert_out_of_stock(self, company, currency, sales_30, sales_7):
        products = self._top_products(company, sales_30).filtered(lambda product: product.is_storable and product.qty_available <= 0)
        if not products:
            return None
        daily = 0.0
        for product in products:
            week = sales_7.get(product.id)
            month = sales_30.get(product.id)
            if week and week['amount']:
                daily += week['amount'] / 7.0
            elif month and month['amount']:
                daily += month['amount'] / 30.0
        count = len(products)
        title = (
            '1 producto de los más vendidos está agotado'
            if count == 1 else
            '%s productos de los más vendidos están agotados' % count
        )
        metric = '%s/día' % self._money(-abs(daily), currency) if daily else 'Sin venta reciente'
        return self._item(
            'out_of_stock', 'urgent', 'fa-cube', title,
            self._join_names([product.display_name for product in products]),
            metric,
            'Pedir ahora',
            self._action('Productos agotados', 'product.product', [['id', 'in', products.ids]]),
            metric_tone='down' if daily else 'plain',
            action_style='primary',
        )

    def _alert_coverage(self, company, sales_30):
        ranked = sorted(sales_30.items(), key=lambda item: item[1]['qty'], reverse=True)[:40]
        products = self.env['product.product'].with_company(company).browse([product_id for product_id, _sale in ranked])
        products = products.filtered(lambda product: product.is_storable and product.qty_available > 0)
        if not products:
            return None
        sellers = self.env['product.supplierinfo'].search([
            ('product_tmpl_id', 'in', products.product_tmpl_id.ids),
            '|', ('company_id', '=', False), ('company_id', '=', company.id),
        ])
        by_template = defaultdict(lambda: self.env['product.supplierinfo'])
        for seller in sellers:
            by_template[seller.product_tmpl_id.id] |= seller

        short = []
        for product in products:
            sold = sales_30.get(product.id) or {}
            daily = (sold.get('qty') or 0.0) / 30.0
            if daily <= 0:
                continue
            delays = [
                seller.delay for seller in by_template[product.product_tmpl_id.id]
                if seller.delay and (not seller.product_id or seller.product_id == product)
            ]
            if not delays:
                continue
            lead = min(delays)
            cover_days = product.qty_available / daily
            if cover_days < lead:
                short.append((product, cover_days, lead))
        if not short:
            return None
        covers = [cover for _product, cover, _lead in short]
        leads = [lead for _product, _cover, lead in short]
        count = len(short)
        if min(covers) < 1 and max(covers) < 1:
            cover_text = 'menos de 1 día'
        elif int(round(min(covers))) == int(round(max(covers))):
            cover_text = self._day_phrase(min(covers))
        else:
            cover_text = 'entre %s y %s' % (self._day_phrase(min(covers)), self._day_phrase(max(covers)))
        lead_text = self._day_phrase(max(leads))
        title = (
            '1 producto se agota antes de que llegue el proveedor'
            if count == 1 else
            '%s productos se agotan antes de que llegue el proveedor' % count
        )
        queda = 'Les queda' if count == 1 and not cover_text.startswith('entre') else 'Les quedan'
        return self._item(
            'coverage', 'today', 'fa-hourglass-half', title,
            '%s %s de venta; el proveedor tarda %s.' % (queda, cover_text, lead_text),
            '1 producto' if count == 1 else '%s productos' % count,
            'Ver lista',
            self._action('Cobertura de stock', 'product.product', [['id', 'in', [product.id for product, _cover, _lead in short]]]),
        )

    def _alert_reorder(self, company, currency):
        if 'stock.warehouse.orderpoint' not in self.env:
            return None
        orderpoints = self.env['stock.warehouse.orderpoint'].search([
            ('company_id', '=', company.id),
            ('product_min_qty', '>', 0),
        ], limit=1000)
        low = orderpoints.filtered(lambda point: point.qty_on_hand < point.product_min_qty)
        if not low:
            return None
        value = 0.0
        vendors = []
        for point in low:
            gap = point.qty_to_order or max(point.product_min_qty - point.qty_on_hand, 0.0)
            value += gap * (point.product_id.standard_price or 0.0)
            seller = point.product_id.seller_ids[:1]
            name = seller.partner_id.name if seller and seller.partner_id else ''
            if name and name not in vendors:
                vendors.append(name)
        count = len(low)
        if vendors:
            detail = '%s %s: %s' % (
                len(vendors),
                'proveedor' if len(vendors) == 1 else 'proveedores',
                self._join_names(vendors),
            )
        else:
            detail = 'Sin proveedor asignado en la ficha'
        title = (
            '1 producto bajo su punto de reorden'
            if count == 1 else
            '%s productos bajo su punto de reorden' % count
        )
        return self._item(
            'reorder', 'today', 'fa-truck', title, detail,
            self._money(value, currency),
            'Generar compras',
            self._action('Reabastecimiento', 'stock.warehouse.orderpoint', [['id', 'in', low.ids]]),
            action_style='primary',
        )

    def _invoice_period(self, today):
        month_start = today.replace(day=1)
        previous_start = month_start - relativedelta(months=1)
        next_start = month_start + relativedelta(months=1)
        return (
            (previous_start, month_start, month_start.replace(day=3), previous_start.month),
            (month_start, next_start, next_start.replace(day=3), month_start.month),
        )

    def _uninvoiced_pos(self, company, date_from, date_to):
        if 'pos.order' not in self.env:
            return 0, 0.0
        start = fields.Datetime.to_string(datetime.combine(date_from, time.min))
        end = fields.Datetime.to_string(datetime.combine(date_to, time.min))
        domain = [
            ('company_id', '=', company.id),
            ('state', 'in', ('paid', 'done')),
            ('account_move', '=', False),
            ('amount_total', '>', 0),
            ('date_order', '>=', start),
            ('date_order', '<', end),
        ]
        groups = self.env['pos.order']._read_group(
            domain, ['company_id'], ['__count', 'amount_total:sum'],
        )
        if not groups:
            return 0, 0.0
        _company, count, amount = groups[0]
        return count or 0, amount or 0.0

    def _alert_to_invoice(self, company, currency, today):
        sale_domain = [
            ['company_id', '=', company.id],
            ['state', '=', 'sale'],
            ['invoice_status', '=', 'to invoice'],
        ]
        sale_groups = self.env['sale.order']._read_group(
            sale_domain, ['company_id'], ['__count', 'amount_total:sum'],
        )
        sale_count, sale_amount = (0, 0.0)
        if sale_groups:
            _company, sale_count, sale_amount = sale_groups[0]
            sale_count = sale_count or 0
            sale_amount = sale_amount or 0.0

        pos_count = 0
        pos_amount = 0.0
        deadline = None
        month_name = ''
        pos_domain = None
        for date_from, date_to, period_deadline, month in self._invoice_period(today):
            count, amount = self._uninvoiced_pos(company, date_from, date_to)
            if not count:
                continue
            pos_count, pos_amount = count, amount
            deadline = period_deadline
            month_name = _MONTHS[month]
            pos_domain = [
                ['company_id', '=', company.id],
                ['state', 'in', ['paid', 'done']],
                ['account_move', '=', False],
                ['amount_total', '>', 0],
                ['date_order', '>=', fields.Datetime.to_string(datetime.combine(date_from, time.min))],
                ['date_order', '<', fields.Datetime.to_string(datetime.combine(date_to, time.min))],
            ]
            break
        if not sale_count and not pos_count:
            return None

        parts = []
        if sale_count:
            parts.append('1 pedido' if sale_count == 1 else '%s pedidos' % sale_count)
        if pos_count:
            parts.append('la factura global de %s' % month_name)
        detail_bits = []
        severity = 'today'
        if deadline:
            due = '%s de %s' % (deadline.day, _MONTHS[deadline.month])
            if deadline < today:
                detail_bits.append('La global venció el %s' % due)
                severity = 'urgent'
            elif (deadline - today).days <= 3:
                detail_bits.append('La global vence el %s' % due)
                severity = 'today'
            else:
                detail_bits.append('La global vence el %s' % due)
                severity = 'review'
        if sale_count and not pos_count:
            detail_bits.append('Pedidos confirmados listos para facturar')
        global_is_due = bool(pos_count and deadline and (deadline < today or (deadline - today).days <= 3))
        if global_is_due or not sale_count:
            action = self._action('Factura global', 'pos.order', pos_domain)
        else:
            action = self._action('Pedidos por facturar', 'sale.order', sale_domain)
        return self._item(
            'to_invoice', severity, 'fa-file-text-o',
            'Por facturar: %s' % ' y '.join(parts),
            '. '.join(detail_bits),
            self._money((sale_amount or 0.0) + (pos_amount or 0.0), currency),
            'Facturar',
            action,
            action_style='primary',
        )

    def _alert_late_purchases(self, company, currency, today):
        domain = [
            ['company_id', '=', company.id],
            ['state', '=', 'purchase'],
            ['date_planned', '!=', False],
            ['date_planned', '<', fields.Datetime.to_string(fields.Datetime.now())],
        ]
        if 'receipt_status' in self.env['purchase.order']._fields:
            domain.append(['receipt_status', 'in', ['pending', 'partial']])
        groups = self.env['purchase.order']._read_group(
            domain, ['company_id'], ['__count', 'amount_total:sum', 'date_planned:min'],
        )
        if not groups:
            return None
        _company, count, amount, oldest = groups[0]
        count = count or 0
        if not count or not oldest:
            return None
        if isinstance(oldest, str):
            oldest = fields.Datetime.to_datetime(oldest)
        oldest_day = fields.Datetime.context_timestamp(self, oldest).date()
        delay_days = (today - oldest_day).days
        if delay_days <= 0:
            detail = 'La recepción venció hoy'
        elif delay_days == 1:
            detail = 'La más antigua lleva 1 día de retraso'
        else:
            detail = 'La más antigua lleva %s días de retraso' % delay_days
        title = '1 compra con entrega atrasada' if count == 1 else '%s compras con entrega atrasada' % count
        return self._item(
            'late_purchase', 'today', 'fa-clock-o', title, detail,
            self._money(amount or 0.0, currency),
            'Ver compras',
            self._action('Compras atrasadas', 'purchase.order', domain),
        )

    def _alert_below_cost(self, company, currency, sales_30):
        ranked = sorted(
            ((product_id, sale) for product_id, sale in sales_30.items() if sale['qty'] > 0),
            key=lambda item: item[1]['qty'],
            reverse=True,
        )[:80]
        if not ranked:
            return None
        products = self.env['product.product'].with_company(company).browse([product_id for product_id, _sale in ranked])
        losses = []
        total_loss = 0.0
        for product in products:
            sale = sales_30.get(product.id) or {}
            qty = sale.get('qty') or 0.0
            cost = product.standard_price or 0.0
            if qty <= 0 or cost <= 0:
                continue
            average = (sale.get('amount') or 0.0) / qty
            if average < cost:
                losses.append(product)
                total_loss += (cost - average) * qty
        if not losses:
            return None
        count = len(losses)
        title = (
            '1 producto se vende por debajo del costo'
            if count == 1 else
            '%s productos se venden por debajo del costo' % count
        )
        return self._item(
            'below_cost', 'review', 'fa-tag', title,
            'El precio cobrado en los últimos 30 días está por debajo del costo.',
            '~%s' % self._money(total_loss, currency),
            'Ajustar precios',
            self._action('Precios bajo costo', 'product.product', [['id', 'in', [product.id for product in losses]]]),
            metric_tone='down',
        )

    def _alert_dead_stock(self, company, currency, sold_ids):
        domain = [
            ('is_storable', '=', True),
            ('qty_available', '>', 0),
            ('id', 'not in', list(sold_ids) or [0]),
        ]
        products = self.env['product.product'].with_company(company)
        count = products.search_count(domain)
        if not count:
            return None
        sample = products.search(domain, limit=200)
        value = sum((product.qty_available or 0.0) * (product.standard_price or 0.0) for product in sample)
        metric = self._money(value, currency)
        if count > len(sample):
            metric = '~%s' % metric
        title = (
            'Stock muerto: 1 producto sin venta en 90 días'
            if count == 1 else
            'Stock muerto: %s productos sin venta en 90 días' % count
        )
        return self._item(
            'dead_stock', 'review', 'fa-history', title,
            'Candidatos a promoción o devolución al proveedor.',
            metric,
            'Ver productos',
            self._action('Stock sin movimiento', 'product.product', [['id', 'in', sample.ids]]),
        )

    def _alert_open_sessions(self, company, currency, today):
        if 'pos.session' not in self.env:
            return None
        start_today = fields.Datetime.to_string(datetime.combine(today, time.min))
        sessions = self.env['pos.session'].search([
            ('config_id.company_id', '=', company.id),
            ('state', 'in', ('opening_control', 'opened', 'closing_control')),
            ('start_at', '!=', False),
            ('start_at', '<', start_today),
        ], order='start_at asc')
        if not sessions:
            return None
        oldest = sessions[0]
        started = fields.Datetime.context_timestamp(self, oldest.start_at).date()
        age = (today - started).days
        since = 'desde ayer' if age <= 1 else 'desde hace %s días' % age
        count = len(sessions)
        title = '1 caja sigue abierta %s' % since if count == 1 else '%s cajas siguen abiertas %s' % (count, since)
        config_name = oldest.config_id.display_name or oldest.name
        difference = 0.0
        try:
            difference = sum(sessions.mapped('cash_register_difference'))
        except Exception:
            _logger.exception('No se pudo calcular la diferencia de caja')
        if count == 1 and abs(difference) >= (currency.rounding or 0.01):
            detail = '%s · diferencia de %s' % (config_name, self._money(difference, currency))
        elif count == 1:
            detail = config_name
        else:
            detail = 'La más antigua es %s' % config_name
        if count == 1:
            action = self._action('Cerrar caja', 'pos.session', res_id=oldest.id)
        else:
            action = self._action('Cajas abiertas', 'pos.session', [['id', 'in', sessions.ids]])
        return self._item(
            'open_session', 'today', 'fa-inbox', title, detail,
            self._money(difference, currency) if abs(difference) >= (currency.rounding or 0.01) else 'Abierta',
            'Cerrar caja',
            action,
            metric_tone='down' if difference < 0 else 'plain',
            action_style='primary',
        )
