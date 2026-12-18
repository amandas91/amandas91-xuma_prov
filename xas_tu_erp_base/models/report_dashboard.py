# -*- coding: utf-8 -*-

from collections import defaultdict
from datetime import datetime, time, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError


class TuErpReportDashboard(models.AbstractModel):
    """Prepara los indicadores de los reportes operativos de TU ERP."""

    _name = 'xas.tuerp.report.dashboard'
    _description = 'Tablero de reportes TU ERP'

    @api.model
    def get_report_data(self, granularity='day', date_from=None, date_to=None):
        """Devuelve información de la compañía activa respetando los permisos del usuario."""
        if granularity not in ('day', 'month'):
            raise ValidationError(_('La agrupación indicada no es válida.'))

        today = fields.Date.context_today(self)
        start_date = fields.Date.to_date(date_from) if date_from else today.replace(day=1)
        end_date = fields.Date.to_date(date_to) if date_to else today
        if start_date > end_date:
            raise ValidationError(_('La fecha inicial no puede ser posterior a la fecha final.'))
        if (end_date - start_date).days > 1095:
            raise ValidationError(_('El periodo máximo permitido es de tres años.'))

        date_start = fields.Datetime.to_string(datetime.combine(start_date, time.min))
        date_end = fields.Datetime.to_string(datetime.combine(end_date + timedelta(days=1), time.min))
        company = self.env.company
        currency = company.currency_id

        inventory = self._inventory_report(company, date_start, date_end)
        customers = self._customer_report(company, date_start, date_end)
        suppliers = self._supplier_report(company, date_start, date_end)
        sales = self._sales_report(company, date_start, date_end, granularity)

        return {
            'company': company.name,
            'currency': {
                'code': currency.name,
                'symbol': currency.symbol,
                'position': currency.position,
                'decimal_places': currency.decimal_places,
            },
            'filters': {
                'granularity': granularity,
                'date_from': fields.Date.to_string(start_date),
                'date_to': fields.Date.to_string(end_date),
            },
            'inventory': inventory,
            'customers': customers,
            'suppliers': suppliers,
            'sales': sales,
        }

    def _inventory_report(self, company, date_start, date_end):
        result = {
            'available': True,
            'message': False,
            'stock': [],
            'top_selling': [],
            'product_count': 0,
            'quantity_on_hand': 0.0,
        }
        try:
            storable_products = self.env['product.product'].search([
                ('active', '=', True),
                ('is_storable', '=', True),
                ('company_id', 'in', (False, company.id)),
            ])
            stock_groups = self.env['stock.quant']._read_group(
                [
                    ('company_id', '=', company.id),
                    ('location_id.usage', '=', 'internal'),
                    ('product_id', 'in', storable_products.ids),
                ],
                groupby=['product_id'],
                aggregates=['quantity:sum', 'reserved_quantity:sum'],
            )
        except AccessError:
            return self._unavailable_report(_('No tienes permisos para consultar existencias.'))

        quantities_by_product = {
            product.id: (quantity, reserved)
            for product, quantity, reserved in stock_groups
        }
        stock_rows = []
        for product in storable_products:
            quantity, reserved = quantities_by_product.get(product.id, (0.0, 0.0))
            stock_rows.append({
                'id': product.id,
                'name': product.display_name,
                'code': product.default_code or '',
                'quantity': quantity,
                'reserved': reserved,
                'available': quantity - reserved,
            })
        stock_rows.sort(key=lambda row: (-row['quantity'], row['name']))
        result['stock'] = stock_rows[:10]
        result['product_count'] = sum(1 for row in stock_rows if row['quantity'] > 0)
        result['quantity_on_hand'] = sum(row['quantity'] for row in stock_rows)

        sold_quantities = defaultdict(float)
        try:
            sale_groups = self.env['sale.report']._read_group(
                [
                    ('company_id', '=', company.id),
                    ('state', 'in', ('sale', 'done')),
                    ('date', '>=', date_start),
                    ('date', '<', date_end),
                    ('product_id', '!=', False),
                    ('order_reference', '=like', 'sale.order,%'),
                ],
                groupby=['product_id'],
                aggregates=['product_uom_qty:sum'],
            )
            for product, quantity in sale_groups:
                sold_quantities[product] += quantity
        except AccessError:
            pass

        try:
            pos_groups = self.env['pos.order.line']._read_group(
                [
                    ('order_id.company_id', '=', company.id),
                    ('order_id.state', 'in', ('paid', 'done', 'invoiced')),
                    ('order_id.date_order', '>=', date_start),
                    ('order_id.date_order', '<', date_end),
                    ('product_id', '!=', False),
                ],
                groupby=['product_id'],
                aggregates=['qty:sum'],
            )
            for product, quantity in pos_groups:
                sold_quantities[product] += quantity
        except AccessError:
            pass

        result['sold_product_count'] = len(sold_quantities)
        result['top_selling'] = [
            {
                'id': product.id,
                'name': product.display_name,
                'code': product.default_code or '',
                'quantity': quantity,
            }
            for product, quantity in sorted(
                sold_quantities.items(),
                key=lambda item: (-item[1], item[0].display_name),
            )[:10]
        ]
        return result

    def _customer_report(self, company, date_start, date_end):
        try:
            partners = self.env['res.partner'].with_context(active_test=False).search(
                [
                    ('customer_rank', '>', 0),
                    ('company_id', 'in', (False, company.id)),
                ],
                order='create_date desc, name',
            )
            last_sales = self._last_partner_dates(
                'sale.order', 'partner_id', 'date_order',
                [('company_id', '=', company.id), ('state', 'in', ('sale', 'done'))],
            )
            pos_sales = self._last_partner_dates(
                'pos.order', 'partner_id', 'date_order',
                [('company_id', '=', company.id), ('state', 'in', ('paid', 'done', 'invoiced'))],
            )
            counts = self._partner_order_counts(
                'sale.order', company, ('sale', 'done'), date_start, date_end,
            )
            for partner_id, count in self._partner_order_counts(
                'pos.order', company, ('paid', 'done', 'invoiced'), date_start, date_end,
            ).items():
                counts[partner_id] = counts.get(partner_id, 0) + count
        except AccessError:
            return self._unavailable_report(_('No tienes permisos para consultar clientes.'))

        for partner_id, last_date in pos_sales.items():
            if partner_id not in last_sales or last_date > last_sales[partner_id]:
                last_sales[partner_id] = last_date
        rows = self._partner_rows(partners, last_sales)
        self._rank_partner_rows(rows, counts)
        return {
            'available': True,
            'message': False,
            'rows': rows[:10],
            'total': len(rows),
            'active': sum(1 for row in rows if row['active']),
            'archived': sum(1 for row in rows if not row['active']),
        }

    def _supplier_report(self, company, date_start, date_end):
        try:
            partners = self.env['res.partner'].with_context(active_test=False).search(
                [
                    ('supplier_rank', '>', 0),
                    ('company_id', 'in', (False, company.id)),
                ],
                order='create_date desc, name',
            )
            last_purchases = self._last_partner_dates(
                'purchase.order', 'partner_id', 'date_order',
                [('company_id', '=', company.id), ('state', 'in', ('purchase', 'done'))],
            )
            counts = self._partner_order_counts(
                'purchase.order', company, ('purchase', 'done'), date_start, date_end,
            )
        except AccessError:
            return self._unavailable_report(_('No tienes permisos para consultar proveedores.'))

        rows = self._partner_rows(partners, last_purchases)
        self._rank_partner_rows(rows, counts)
        return {
            'available': True,
            'message': False,
            'rows': rows[:10],
            'total': len(rows),
            'active': sum(1 for row in rows if row['active']),
            'archived': sum(1 for row in rows if not row['active']),
        }

    def _partner_order_counts(self, model_name, company, states, date_start, date_end):
        """Cuenta documentos confirmados del periodo, sin multiplicar sus líneas."""
        groups = self.env[model_name]._read_group(
            [('company_id', '=', company.id), ('state', 'in', states),
             ('date_order', '>=', date_start), ('date_order', '<', date_end),
             ('partner_id', '!=', False)],
            groupby=['partner_id'], aggregates=['__count'],
        )
        return {partner.id: count for partner, count in groups}

    def _rank_partner_rows(self, rows, counts):
        """Ordena todo el directorio antes de seleccionar sus diez primeros."""
        for row in rows:
            row['operation_count'] = counts.get(row['id'], 0)
        rows.sort(key=lambda row: (-row['operation_count'], row['name'], row['id']))

    def _sales_report(self, company, date_start, date_end, granularity):
        totals = defaultdict(lambda: {'amount': 0.0, 'orders': 0, 'sale_amount': 0.0, 'pos_amount': 0.0})
        try:
            sale_groups = self.env['sale.report']._read_group(
                [
                    ('company_id', '=', company.id),
                    ('state', 'in', ('sale', 'done')),
                    ('date', '>=', date_start),
                    ('date', '<', date_end),
                    ('order_reference', '=like', 'sale.order,%'),
                ],
                groupby=['date:%s' % granularity],
                aggregates=['order_reference:count_distinct', 'price_total:sum'],
            )
            for period, order_count, amount in sale_groups:
                key = self._period_key(period, granularity)
                totals[key]['amount'] += amount
                totals[key]['sale_amount'] += amount
                totals[key]['orders'] += order_count

            pos_groups = self.env['pos.order']._read_group(
                [
                    ('company_id', '=', company.id),
                    ('state', 'in', ('paid', 'done', 'invoiced')),
                    ('date_order', '>=', date_start),
                    ('date_order', '<', date_end),
                ],
                groupby=['date_order:%s' % granularity],
                aggregates=['__count', 'amount_total:sum'],
            )
            for period, order_count, amount in pos_groups:
                key = self._period_key(period, granularity)
                totals[key]['amount'] += amount
                totals[key]['pos_amount'] += amount
                totals[key]['orders'] += order_count
        except AccessError:
            return self._unavailable_report(_('No tienes permisos para consultar ventas.'))

        rows = [
            {
                'period': period,
                'label': self._period_label(period, granularity),
                **values,
            }
            for period, values in sorted(totals.items())
        ]
        amount_total = sum(row['amount'] for row in rows)
        order_total = sum(row['orders'] for row in rows)
        return {
            'available': True,
            'message': False,
            'rows': rows,
            'amount_total': amount_total,
            'order_total': order_total,
            'average_ticket': amount_total / order_total if order_total else 0.0,
        }

    def _last_partner_dates(self, model_name, partner_field, date_field, domain):
        values = {}
        groups = self.env[model_name]._read_group(
            domain + [(partner_field, '!=', False)],
            groupby=[partner_field],
            aggregates=['%s:max' % date_field],
        )
        for partner, last_date in groups:
            values[partner.id] = last_date
        return values

    def _partner_rows(self, partners, last_dates):
        return [
            {
                'id': partner.id,
                'name': partner.display_name,
                'tax_id': partner.vat or '',
                'email': partner.email or '',
                'phone': partner.phone or '',
                'active': partner.active,
                'status': _('Activo') if partner.active else _('Archivado'),
                'created_at': fields.Datetime.to_string(partner.create_date) if partner.create_date else False,
                'last_activity': fields.Datetime.to_string(last_dates.get(partner.id))
                if last_dates.get(partner.id) else False,
            }
            for partner in partners
        ]

    def _period_key(self, period, granularity):
        period_date = self._period_date(period, granularity)
        return period_date.strftime('%Y-%m' if granularity == 'month' else '%Y-%m-%d')

    def _period_label(self, period, granularity):
        period_date = self._period_date(period, granularity)
        if granularity == 'month':
            months = (
                _('Enero'), _('Febrero'), _('Marzo'), _('Abril'), _('Mayo'), _('Junio'),
                _('Julio'), _('Agosto'), _('Septiembre'), _('Octubre'), _('Noviembre'), _('Diciembre'),
            )
            return '%s %s' % (months[period_date.month - 1], period_date.year)
        return period_date.strftime('%d/%m/%Y')

    def _period_date(self, period, granularity):
        """Normaliza los grupos temporales devueltos por PostgreSQL y el ORM."""
        if isinstance(period, datetime):
            return period.date()
        if isinstance(period, str) and granularity == 'month' and len(period) == 7:
            period = '%s-01' % period
        return fields.Date.to_date(period)

    def _unavailable_report(self, message):
        return {'available': False, 'message': message}
