"""Integración de datos SW en los tableros nativos de Odoo Community."""
import json
import logging
import re
from datetime import timedelta
from odoo import api, fields, models, sql_db
from odoo.exceptions import AccessError, UserError
from .inventory import central_only

_logger = logging.getLogger(__name__)


class SpreadsheetDashboard(models.Model):
    _inherit = 'spreadsheet.dashboard'

    xas_sw_environment = fields.Selection([('test', 'Demo SW'), ('production', 'Producción SW')],
        string='Tablero de timbres SW', groups='base.group_system')

    def _sw_authorize(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('El tablero SW está reservado a administración.')
        central_only(self.env)

    @api.model
    def _sw_dashboard_clients(self):
        self._sw_authorize()
        self.env.cr.execute('SELECT datname FROM pg_database WHERE NOT datistemplate AND datallowconn')
        names = [r[0] for r in self.env.cr.fetchall() if r[0] != self.env.cr.dbname]
        clients, errors = [], []
        for name in names:
            try:
                with sql_db.db_connect(name).cursor() as cr:
                    cr.execute('SET TRANSACTION READ ONLY')
                    cr.execute("SELECT to_regclass('ir_module_module')")
                    if not cr.fetchone()[0]:
                        continue
                    cr.execute("SELECT 1 FROM ir_module_module WHERE name='xas_sw_cfdi_client' AND state='installed'")
                    if not cr.fetchone():
                        continue
                    cr.execute("SELECT key,value FROM ir_config_parameter WHERE key IN ('xas_sw_cfdi.enabled','xas_sw_cfdi.demo_mode')")
                    config = dict(cr.fetchall())
                    cr.execute('''SELECT c.id, p.name, p.vat, ip.vat,
                        coalesce(i.registered,false), s.provider
                        FROM res_company c JOIN res_partner p ON p.id=c.partner_id
                        LEFT JOIN l10n_mx_cfdi_issuer i ON i.company_id=c.id
                        LEFT JOIN res_partner ip ON ip.id=i.partner_id
                        LEFT JOIN l10n_mx_cfdi_cfdi_service s ON s.id=i.service_id
                        ORDER BY c.id,i.id''')
                    seen = set()
                    for company, title, rfc, issuer_rfc, registered, provider in cr.fetchall():
                        identity = (company, issuer_rfc or '')
                        if identity in seen:
                            continue
                        seen.add(identity)
                        rfc = (rfc or '').strip().upper()
                        clients.append(dict(database=name, company=title, rfc=rfc,
                            issuer_rfc=(issuer_rfc or '').strip().upper(), registered=registered,
                            provider=provider, enabled=config.get('xas_sw_cfdi.enabled') == 'True',
                            demo=config.get('xas_sw_cfdi.demo_mode') == 'True'))
            except Exception:
                # No detalles SQL ni secretos en el HTML. Un fallo no simula un saldo cero.
                _logger.warning('No se pudo leer la configuración SW de %s', name)
                errors.append(name)
        return clients, errors


    @api.model
    def _sw_publish_dashboards(self):
        central = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        for xmlid in ('xas_sw_cfdi.dashboard_production', 'xas_sw_cfdi.dashboard_test'):
            dashboard = self.env.ref(xmlid, raise_if_not_found=False)
            if dashboard:
                dashboard.write({'is_published': self.env.cr.dbname == central})

    def _get_serialized_readonly_dashboard(self):
        self.ensure_one()
        if not self.xas_sw_environment:
            return super()._get_serialized_readonly_dashboard()
        self._sw_authorize()
        stock = self.env['xas.sw.stock']._locked(self.xas_sw_environment)
        sync_ok = True
        try:
            with self.env.cr.savepoint():
                stock._sync_remote()
        except UserError:
            sync_ok = False
        data = json.loads(super()._get_serialized_readonly_dashboard())
        cutoff = fields.Datetime.to_string(fields.Datetime.now() - timedelta(days=30))
        for pivot_id in ('7', '8', '9'):
            data['snapshot']['pivots'][pivot_id]['domain'].append(['create_date', '>=', cutoff])
        clients, errors = self._sw_dashboard_clients()
        sheet = next(s for s in data['snapshot']['sheets'] if s['id'] == 'sw_config')
        cells = sheet['cells']
        now = fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime('%d/%m/%Y %H:%M')
        cells['A2'] = 'Consulta de configuración: %s. Recarga el tablero para volver a consultar otras bases.' % now
        central_mode = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.environment', 'test')
        # Texto explícito: un nombre iniciado por = nunca se interpreta como fórmula.
        def literal(value):
            value = str(value or '')
            return "'" + value if value.startswith(('=', '+', '-', '@')) else value
        for row, c in enumerate(clients, 5):
            status = ('Registrado localmente' if c['registered'] and c['provider'] == 'swsapien'
                and c['rfc'] and c['rfc'] == c['issuer_rfc'] else 'Revisar emisor / CSD')
            values = [c['database'], c['company'], c['rfc'] or 'Sin RFC',
                'RFC público de demo' if c['rfc'] == 'EKU9003173C9' else 'RFC propio' if c['rfc'] else 'Sin RFC',
                'Demo' if c['demo'] else 'Producción',
                'Habilitado' if c['enabled'] else 'Deshabilitado', status,
                'Cuenta central en pruebas: revisar ambiente' if not c['demo'] and central_mode == 'test' else '']
            for col, value in zip('ABCDEFGH', values):
                cells[f'{col}{row}'] = literal(value)
        for row, name in enumerate(errors, len(clients) + 6):
            cells[f'A{row}'] = literal(name)
            cells[f'B{row}'] = 'No se pudo consultar; configuración desconocida'
        overview = next(s for s in data['snapshot']['sheets'] if s['id'] == 'sw_summary')
        overview['cells']['A121'] = cells['A2'] + ' Esta sección no aplica los filtros Base / RFC.'
        for cell, value in cells.items():
            match = re.fullmatch(r'([A-H])(\d+)', cell)
            if match and int(match[2]) >= 5:
                overview['cells'][match[1] + str(int(match[2]) + 120)] = value
        # Native row visibility keeps small accounts compact without removing formulas.
        wallet_count = min(25, self.env['xas.sw.wallet'].search_count([
            ('xas_environment', '=', self.xas_sw_environment)]))
        order_count = min(25, self.env['xas.sw.order'].search_count([
            ('xas_wallet_id.xas_environment', '=', self.xas_sw_environment)]))
        for start, count in ((59, wallet_count), (91, order_count)):
            for row in range(start, start + max(1, count)):
                overview['rows'].setdefault(str(row - 1), {})['size'] = 48 if start == 91 else 30
            for row in range(start + max(1, count), start + 25):
                overview['rows'].setdefault(str(row - 1), {})['isHidden'] = True
        for row in range(124, 125 + len(clients) + len(errors)):
            overview['rows'].setdefault(str(row - 1), {})['size'] = 46
            overview['merges'].append('H%s:M%s' % (row, row))
        last_config_row = max(126, len(clients) + len(errors) + 126)
        for row in range(last_config_row + 1, overview['rowNumber'] + 1):
            overview['rows'].setdefault(str(row - 1), {})['isHidden'] = True
        data_sheet = next(s for s in data['snapshot']['sheets'] if s['id'] == 'sw_data')
        data_sheet['cells']['B20'] = str(len({c['database'] for c in clients}))
        if sync_ok:
            data_sheet['cells']['B12'] = str(stock.xas_remote_balance)
            data_sheet['cells']['B14'] = str(100 * stock.xas_remote_balance / max(1,
                stock.xas_remote_balance, stock.xas_remote_assigned))
            data_sheet['cells']['B15'] = str(stock.xas_remote_sellable)
            timestamp = fields.Datetime.context_timestamp(self, stock.xas_remote_at).strftime('%d/%m/%Y %H:%M:%S')
            overview['cells']['A50'] = 'SW consultado: %s. Saldo central: %s; pendientes de respaldo: %s. Los filtros Base/RFC aplican sólo a clientes.' % (timestamp, stock.xas_remote_balance, stock.xas_remote_committed)
            if stock.xas_reorder_status == 'low':
                overview['cells']['A50'] = 'REPOSICIÓN NECESARIA: disponibles %s; punto de reorden %s. Contacta a ventas de SW para reponer. %s' % (stock.xas_remote_sellable, stock.xas_reorder_point, overview['cells']['A50'])
            elif stock.xas_reorder_status == 'disabled':
                overview['cells']['A50'] += ' Configura el punto de reorden en Ajustes → Timbres SW.'
        else:
            for cell in ('B12', 'B14', 'B15'):
                data_sheet['cells'][cell] = 'No disponible'
            overview['cells']['A50'] = 'No se pudo consultar SW. La disponibilidad actual es desconocida; las nuevas compras requieren una consulta válida.'
        return json.dumps(data)


class WalletDashboard(models.Model):
    _inherit = 'xas.sw.wallet'

    xas_total_credited = fields.Integer(string='Acreditados históricos', compute='_compute_dashboard_details')
    xas_net_credited = fields.Integer(string='Acreditados netos', compute='_compute_dashboard_details')
    xas_last_purchase = fields.Datetime(string='Última orden pagada (creación)', compute='_compute_dashboard_details')
    xas_last_credit = fields.Datetime(string='Último abono', compute='_compute_dashboard_details')
    xas_last_stamp = fields.Datetime(string='Último consumo confirmado', compute='_compute_dashboard_details')

    def _compute_dashboard_details(self):
        central_only(self.env)
        ledger = self.env['xas.sw.ledger'].search([('xas_wallet_id', 'in', self.ids),
            ('xas_kind', 'in', ['credit', 'test_debit', 'consume'])], order='create_date desc, id desc')
        orders = self.env['xas.sw.order'].search([('xas_wallet_id', 'in', self.ids),
            ('xas_state', 'in', ['credited', 'paid_waiting_stock'])], order='create_date desc, id desc')
        for wallet in self:
            moves = ledger.filtered(lambda r: r.xas_wallet_id == wallet)
            credits = moves.filtered(lambda r: r.xas_kind == 'credit')
            withdrawals = moves.filtered(lambda r: r.xas_kind == 'test_debit')
            consumed = moves.filtered(lambda r: r.xas_kind == 'consume')
            paid = orders.filtered(lambda r: r.xas_wallet_id == wallet)
            wallet.xas_total_credited = sum(credits.mapped('xas_quantity'))
            wallet.xas_net_credited = wallet.xas_total_credited - sum(withdrawals.mapped('xas_quantity'))
            wallet.xas_last_purchase = paid[:1].create_date if paid else False
            wallet.xas_last_credit = credits[:1].create_date if credits else False
            wallet.xas_last_stamp = consumed[:1].create_date if consumed else False


class DashboardMenu(models.Model):
    _inherit = 'ir.ui.menu'

    def _visible_menu_ids(self, debug=False):
        visible = super()._visible_menu_ids(debug=debug)
        central = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        if self.env.cr.dbname != central:
            menu = self.env.ref('xas_sw_cfdi.menu_dashboard', raise_if_not_found=False)
            if menu:
                return visible - {menu.id}
        return visible


class OrderDashboard(models.Model):
    _inherit = 'xas.sw.order'

    xas_database = fields.Char(related='xas_wallet_id.xas_database', string='Base', readonly=True)
    xas_rfc = fields.Char(related='xas_wallet_id.xas_rfc', string='RFC', readonly=True)
