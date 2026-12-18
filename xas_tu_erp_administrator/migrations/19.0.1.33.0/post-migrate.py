# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Relaciona historiales pendientes con los soportes que todavía existen."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    histories = env['xas.tuerp.database.deletion.history'].search([
        ('xas_original_instance_id', '!=', False),
    ])
    SupportRequest = env['xas.tuerp.support.request']
    for history in histories:
        support_requests = SupportRequest.search([
            ('xas_instance_id', '=', history.xas_original_instance_id),
        ])
        if support_requests:
            history.with_context(xas_allow_history_finalize=True).write({
                'xas_support_request_ids': [(4, support_id) for support_id in support_requests.ids],
            })
