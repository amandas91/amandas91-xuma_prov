"""Read-only paid coverage; independent of editable instance subscription dates."""
from datetime import timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from dateutil.relativedelta import relativedelta
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PlanPeriod(models.Model):
    _name = 'xas.tuerp.plan.period'
    _description = 'Periodo de plan pagado'
    _order = 'date_start desc, id desc'
    name = fields.Char('Periodo', compute='_compute_name', store=True)
    instance_id = fields.Many2one('xas.tuerp.customer.instance', string='Instancia', required=True, ondelete='restrict', index=True)
    transaction_id = fields.Many2one('xas.tuerp.mercado.pago.transaction', string='Pago', required=True, ondelete='restrict', index=True)
    installment_key = fields.Char('Referencia del pago o cuota', required=True, index=True)
    plan_id = fields.Many2one('xas.tuerp.subscription.plan', string='Plan', required=True, ondelete='restrict')
    plan_color = fields.Char(related='plan_id.xas_card_color', string='Color del plan')
    date_start = fields.Date('Activo desde', required=True, index=True)
    date_end = fields.Date('Activo hasta (inclusive)', required=True)
    days = fields.Integer('Días de cobertura', compute='_compute_name', store=True)
    _unique_installment = models.Constraint('UNIQUE(transaction_id, installment_key)', 'El pago ya tiene un periodo registrado.')

    @api.depends('plan_id.name', 'date_start', 'date_end')
    def _compute_name(self):
        for record in self:
            record.days = (record.date_end - record.date_start).days + 1 if record.date_start and record.date_end else 0
            record.name = '%s · %s días' % (record.plan_id.name, record.days)


class PeriodInstance(models.Model):
    _inherit = 'xas.tuerp.customer.instance'
    plan_period_ids = fields.One2many('xas.tuerp.plan.period', 'instance_id', string='Periodos pagados')
    plan_period_count = fields.Integer('Periodos pagados', compute='_compute_plan_period_count')

    @api.depends('plan_period_ids')
    def _compute_plan_period_count(self):
        counts = dict(self.env['xas.tuerp.plan.period']._read_group([('instance_id', 'in', self.ids)], ['instance_id'], ['__count']))
        for record in self:
            record.plan_period_count = counts.get(record, 0)

    def action_view_plan_periods(self):
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id('xas_tu_erp_administrator.action_plan_periods')
        action.update(domain=[('instance_id', '=', self.id)], context={'default_instance_id': self.id})
        return action


class PeriodTransaction(models.Model):
    _inherit = 'xas.tuerp.mercado.pago.transaction'

    def _record_paid_period(self, data, recurring=True):
        self.ensure_one()
        if not self.xas_instance_id or not self.xas_plan_id:
            return False
        payment = (data.get('payment') or {}) if recurring else data
        if (payment.get('status') or data.get('status')) != 'approved':
            return False
        if str(data.get('external_reference') or '') != self.xas_external_reference or data.get('currency_id') != self.xas_currency_id.name or Decimal(str(data.get('transaction_amount', 0))) != Decimal(str(self.xas_amount)):
            raise ValidationError('El pago no coincide con la transacción del historial.')
        if recurring and str(data.get('preapproval_id') or '') != self.xas_preapproval_id:
            raise ValidationError('La cuota no coincide con la suscripción del historial.')
        paid_at = self._mercado_pago_datetime((data.get('debit_date') or data.get('date_created')) if recurring else data.get('date_approved'))
        if not data.get('id') or not paid_at:
            raise ValidationError('El pago aprobado no tiene referencia y fecha suficientes para el calendario.')
        key = ('quota:' if recurring else 'payment:') + str(data['id'])
        self.env.cr.execute('UPDATE xas_tuerp_mercado_pago_transaction SET write_date=NOW() WHERE id=%s', [self.id])
        periods = self.env['xas.tuerp.plan.period'].sudo()
        period = periods.search([('transaction_id', '=', self.id), ('installment_key', '=', key)], limit=1)
        if period:
            return period
        start = paid_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo('America/Mexico_City')).date()
        end = start + (relativedelta(years=self.xas_billing_years) if self.xas_billing_period == 'yearly' else relativedelta(months=1))
        return periods.create({'instance_id': self.xas_instance_id.id, 'transaction_id': self.id,
                               'installment_key': key, 'plan_id': self.xas_plan_id.id, 'date_start': start, 'date_end': end})

    def _backfill_paid_periods(self):
        """Read provider evidence only: never reconcile, grant or charge."""
        for transaction in self:
            if transaction.xas_payment_flow == 'subscription' and transaction.xas_preapproval_id:
                from urllib.parse import urlencode
                offset = 0
                seen = set()
                while True:
                    page = transaction._api_request('GET', '/authorized_payments/search?' + urlencode({'preapproval_id': transaction.xas_preapproval_id, 'offset': offset}))
                    results = page.get('results') or []
                    keys = {str(invoice.get('id')) for invoice in results}
                    if seen.intersection(keys):
                        raise ValidationError('El proveedor repitió una página del historial. Revisa la paginación antes de continuar.')
                    seen.update(keys)
                    for invoice in results:
                        transaction._record_paid_period(invoice)
                    offset += len(results)
                    total = (page.get('paging') or {}).get('total')
                    if not results or (total is not None and offset >= total) or len(results) < ((page.get('paging') or {}).get('limit') or 20):
                        break
            elif transaction.xas_payment_flow == 'checkout' and transaction.xas_payment_id:
                transaction._record_paid_period(transaction._api_request('GET', '/v1/payments/%s' % transaction.xas_payment_id), recurring=False)
        return True
