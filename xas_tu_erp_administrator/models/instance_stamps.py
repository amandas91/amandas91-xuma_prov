"""Resumen de timbres por instancia, sin llamadas externas ni cambios de saldo."""
from markupsafe import Markup
from odoo import fields, models
from odoo.exceptions import AccessError
from odoo.tools.misc import format_datetime


STAMP_HELP = {
    'RFC': 'RFC al que pertenece el saldo o la operación. La identidad del saldo es base + RFC + ambiente; otra base no comparte estos timbres.',
    'Ambiente': 'Pruebas: operaciones de demo sin validez fiscal. Producción: operaciones reales. Sus saldos y cuentas se mantienen separados.',
    'Acreditados históricos': 'Suma de todos los abonos del libro de movimientos (compras y créditos registrados). Los retiros y consumos no reducen este acumulado histórico.',
    'Acreditados netos': 'Acreditados históricos menos retiros de prueba registrados. Es el total acreditado que permanece después de esos ajustes; aún incluye los timbres consumidos y reservados.',
    'Consumidos': 'Timbres confirmados como utilizados. Cancelar un CFDI no devuelve el timbre consumido.',
    'Reservados': 'Timbres apartados para solicitudes enviadas o pendientes de conciliación. No están disponibles para una nueva emisión.',
    'Disponibles': 'Saldo local listo para timbrar: acreditados netos menos consumidos y reservados. Un bloqueo comercial puede impedir utilizarlo aunque sea mayor que cero.',
    'Bloqueado': 'Indica si el saldo requiere revisión por un pago, reembolso o disputa. No significa que se hayan eliminado sus timbres ni que el PAC haya desactivado la cuenta.',
    'Usuario SW': 'Correo identificador de la cuenta hija en Smart Web. Puede ser un alias generado; no es el usuario para entrar a TU ERP.',
    'ID en SW': 'Identificador único asignado por Smart Web a esa cuenta. Sirve para identificarla y conciliar operaciones; no es una contraseña ni un token.',
    'Abono por conciliar': 'Sí: se intentó transferir saldo a la cuenta hija y falta confirmar el resultado. Debe revisarse en SW antes de repetir el abono para evitar duplicarlo.',
    'Fecha': 'Fecha y hora de creación de la orden de compra, en tu zona horaria. No es necesariamente la fecha de pago o acreditación.',
    'Referencia': 'Identificador único de la orden de compra. Permite relacionar la compra, el pago de Mercado Pago y la acreditación.',
    'Timbres': 'Cantidad incluida en la bolsa de esta orden. Una orden pendiente no aumenta el saldo disponible.',
    'Importe': 'Importe total de la orden, en la moneda indicada. Su presencia no confirma que el pago haya sido acreditado.',
    'Entrega SW': 'Pendiente: compra acreditada con abono remoto pendiente. Abono enviado: intención guardada antes de llamar a SW. Bolsa abonada: respuesta confirmada. Requiere conciliación: no se reenviará por suposición. Histórica: no se ha entregado automáticamente como bolsa.',
    'Moneda': 'Moneda del importe mostrado; por ejemplo, MXN para pesos mexicanos.',
}
STATE_HELP = {
    'child': 'Alta pendiente: el registro local existe, pero no se confirmó el alta remota. Registrada: el alta se confirmó en SW. No comprueba en tiempo real si la cuenta continúa activa o tiene saldo remoto.',
    'order': 'Pendiente de pago: sin crédito. Pagado: falta inventario: pago reconocido, aún sin crédito. Timbres acreditados: el saldo se abonó. Reembolso o disputa: revisar: requiere revisión administrativa.',
}


class InstanceStamps(models.Model):
    _inherit = 'xas.tuerp.customer.instance'

    xas_stamp_summary = fields.Html(string='Resumen de timbres', compute='_compute_stamp_summary', sanitize=True)

    xas_stamp_available = fields.Integer(
        string='Timbres disponibles', compute='_compute_stamp_available',
        help='Suma del saldo disponible de todos los RFC de esta base en el ambiente activo del servicio. Excluye timbres consumidos y reservados; pruebas y producción no se suman.')

    def _compute_stamp_available(self):
        for instance in self:
            instance._stamp_access()
            instance.xas_stamp_available = 0
        if 'xas.sw.wallet' not in self.env or 'xas.sw.broker' not in self.env:
            return
        environment = self.env['xas.sw.broker']._environment()
        for instance in self:
            if instance.xas_database_name:
                wallets = self.env['xas.sw.wallet'].search([
                    ('xas_database', '=', instance.xas_database_name),
                    ('xas_environment', '=', environment)])
                instance.xas_stamp_available = sum(wallets.mapped('xas_balance'))

    def action_available_stamp_wallets(self):
        action = self.action_stamp_wallets()
        if 'xas.sw.broker' in self.env:
            action['domain'].append(('xas_environment', '=', self.env['xas.sw.broker']._environment()))
        return action

    def _stamp_access(self):
        central = self.env['ir.config_parameter'].sudo().get_param('xas_sw_cfdi.central_db', 'ADMIN_TU_ERP')
        if self.env.cr.dbname != central or not self.env.user.has_group('base.group_system'):
            raise AccessError('El resumen de timbres está reservado a administración central.')
        self.check_access('read')

    def _stamp_help(self, text):
        return Markup(' <abbr class="text-info" title="%s" aria-label="%s">ⓘ</abbr>') % (text, text)

    def _stamp_table(self, headings, rows, kind=None):
        head = Markup('').join(Markup('<th>%s%s</th>') % (
            h, self._stamp_help(STATE_HELP[kind] if h == 'Estado' and kind in STATE_HELP else STAMP_HELP[h])
            if h in STAMP_HELP or (h == 'Estado' and kind in STATE_HELP) else '') for h in headings)
        body = Markup('').join(Markup('<tr>%s</tr>') % Markup('').join(
            Markup('<td>%s</td>') % (v if v is not None and v is not False else '—') for v in row) for row in rows)
        if not rows:
            body = Markup('<tr><td colspan="%s" class="text-muted text-center py-3">Sin registros para esta base.</td></tr>') % len(headings)
        return Markup('<div class="table-responsive"><table class="table table-sm table-hover"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>') % (head, body)

    def _compute_stamp_summary(self):
        available = all(name in self.env for name in ('xas.sw.wallet', 'xas.sw.order', 'xas.sw.child.account'))
        for instance in self:
            instance._stamp_access()
            if not available:
                instance.xas_stamp_summary = '<p>El servicio de timbres no está instalado en administración.</p>'
                continue
            database = instance.xas_database_name
            if not database:
                instance.xas_stamp_summary = '<p>Esta instancia aún no tiene una base asignada.</p>'
                continue
            wallets = self.env['xas.sw.wallet'].search([('xas_database', '=', database)])
            domain = [('xas_wallet_id.xas_database', '=', database)]
            orders = self.env['xas.sw.order'].search(domain, order='id desc', limit=20)
            children = self.env['xas.sw.child.account'].search(domain)
            parts = [Markup('<p class="text-muted">Registros centrales de %s. Pruebas y producción se muestran por separado. No consulta el saldo remoto de SW.</p>') % database]
            for key, label in [('production', 'Producción'), ('test', 'Pruebas / demo')]:
                ws = wallets.filtered(lambda w: w.xas_environment == key)
                purchased = self.env['xas.sw.order']._read_group([
                    ('xas_wallet_id', 'in', ws.ids), ('xas_state', '=', 'credited')], [], ['xas_quantity:sum'])[0][0] or 0
                parts.append(Markup('<h4 class="mt-3">%s%s</h4><div class="row g-2 mb-3">') % (label, self._stamp_help('Comprobantes reales y saldo productivo de esta base.' if key == 'production' else 'Operaciones de prueba, separadas de producción. No son timbres productivos.')))
                for title, value, help_text in [
                    ('Comprados y acreditados', purchased, 'Suma de las cantidades de las órdenes con estado Timbres acreditados para esta base y ambiente, agrupando sus RFC. Es un histórico de compras, no el saldo restante. Excluye créditos manuales, órdenes pendientes y órdenes en revisión.'),
                    ('Consumidos', sum(ws.mapped('xas_consumed')), 'Suma de los consumidos de todos los RFC de esta base y ambiente. ' + STAMP_HELP['Consumidos']),
                    ('Reservados', sum(ws.mapped('xas_reserved')), 'Suma de los reservados de todos los RFC de esta base y ambiente. ' + STAMP_HELP['Reservados']),
                    ('Disponibles', sum(ws.mapped('xas_balance')), 'Suma de los disponibles de todos los RFC de esta base y ambiente. ' + STAMP_HELP['Disponibles'])]:
                    parts.append(Markup('<div class="col-6 col-lg-3"><div class="border rounded p-3 h-100 bg-light" title="%s"><div class="text-muted">%s%s</div><strong class="fs-3 text-success">%s</strong></div></div>') % (help_text, title, self._stamp_help(help_text), value))
                parts.append(Markup('</div>'))
            parts.append(Markup('<h4 class="mt-4">Saldos por RFC y ambiente</h4><p class="text-muted">Los acreditados históricos incluyen compras y abonos registrados. Los netos descuentan los retiros o ajustes; no se trasladan timbres entre RFC.</p>'))
            parts.append(instance._stamp_table(['RFC', 'Ambiente', 'Acreditados históricos', 'Acreditados netos', 'Consumidos', 'Reservados', 'Disponibles', 'Bloqueado'], [
                [w.xas_rfc, dict(w._fields['xas_environment']._description_selection(self.env))[w.xas_environment], w.xas_total_credited,
                 w.xas_net_credited, w.xas_consumed, w.xas_reserved, w.xas_balance, 'Sí' if w.xas_blocked else 'No'] for w in wallets]))
            parts.append(Markup('<h4 class="mt-4">Cuentas registradas en Smart Web</h4>'))
            parts.append(instance._stamp_table(['RFC', 'Ambiente', 'Usuario SW', 'ID en SW', 'Estado', 'Abono por conciliar'], [
                [c.xas_rfc, dict(c._fields['xas_environment']._description_selection(self.env))[c.xas_environment], c.xas_email, c.xas_user_id,
                 dict(c._fields['xas_state']._description_selection(self.env))[c.xas_state], 'Sí' if c.xas_funding_pending else 'No'] for c in children], kind='child'))
            parts.append(Markup('<h4 class="mt-4">Últimas compras</h4><p class="text-muted">Se muestran las 20 últimas órdenes, incluyendo pendientes. Usa Ver compras para consultar todo el historial. Los importes se muestran por moneda.</p>'))
            parts.append(instance._stamp_table(['Fecha', 'RFC', 'Ambiente', 'Referencia', 'Timbres', 'Importe', 'Moneda', 'Estado', 'Entrega SW'], [
                [format_datetime(self.env, o.create_date), o.xas_wallet_id.xas_rfc,
                 dict(o.xas_wallet_id._fields['xas_environment']._description_selection(self.env))[o.xas_wallet_id.xas_environment],
                 o.xas_reference, o.xas_quantity, '%.2f' % o.xas_amount, o.xas_currency_id.name,
                 dict(o._fields['xas_state']._description_selection(self.env))[o.xas_state],
                 dict(o._fields['xas_sw_delivery_state']._description_selection(self.env)).get(o.xas_sw_delivery_state,'Histórica')] for o in orders[:20]], kind='order'))
            parts.append(Markup('<div class="border rounded p-3 mt-3 bg-light"><h5>Cómo leer los saldos</h5><p class="mb-1">Comprados es un acumulado, no el saldo que queda. Acreditados netos = acreditados históricos − retiros de prueba. Disponibles = acreditados netos − consumidos − reservados.</p><p class="mb-0">Ejemplo: 30 acreditados − 20 retirados − 1 consumido − 0 reservados = 9 disponibles. Los iconos ⓘ explican cada indicador y columna al pasar el cursor. Todos los valores se consultan en TU ERP; no representan una lectura en tiempo real del PAC.</p></div>'))
            instance.xas_stamp_summary = Markup('').join(parts)

    def _stamp_action(self, model, title):
        self.ensure_one()
        self._stamp_access()
        if model not in self.env:
            raise AccessError('El servicio de timbres no está instalado.')
        field = 'xas_database' if model == 'xas.sw.wallet' else 'xas_wallet_id.xas_database'
        return {'type': 'ir.actions.act_window', 'name': title, 'res_model': model,
            'view_mode': 'list,form', 'domain': [(field, '=', self.xas_database_name or '')],
            'context': {'create': False, 'edit': False, 'delete': False}}

    def action_stamp_wallets(self):
        return self._stamp_action('xas.sw.wallet', 'Saldos de timbres de esta base')

    def action_stamp_orders(self):
        return self._stamp_action('xas.sw.order', 'Compras de timbres de esta base')

    def action_stamp_children(self):
        action = self._stamp_action('xas.sw.child.account', 'Cuentas SW de esta base')
        action['view_mode'] = 'list'
        return action

    def action_stamp_usage(self):
        return self._stamp_action('xas.sw.stamp', 'Timbrados y reservas de esta base')
