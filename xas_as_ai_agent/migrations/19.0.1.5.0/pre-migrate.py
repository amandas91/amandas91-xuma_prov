# Coder: Giovany Villarreal (giv@analytica.space)
from odoo import api, SUPERUSER_ID
from odoo.tools import html2plaintext


def migrate(cr, version):
    """Retira el almacenamiento anterior sólo si el historial está conservado."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    targets = ['xas.ai.ticket.message', 'xas.ai.ticket']
    cr.execute("SELECT to_regclass('xas_ai_ticket')")
    if cr.fetchone()[0]:
        cr.execute('SELECT id, xas_database, xas_requester FROM xas_ai_ticket ORDER BY id')
        for old_id, database, login in cr.fetchall():
            cr.execute('''SELECT data.res_id FROM ir_model_data data
                JOIN xas_tuerp_support_request support ON support.id = data.res_id
                JOIN xas_tuerp_customer_instance instance ON instance.id = support.xas_instance_id
                WHERE data.module = 'xas_as_ai_agent' AND data.name = %s
                  AND data.model = 'xas.tuerp.support.request'
                  AND instance.xas_database_name = %s AND support.xas_requested_by_login = %s''',
                ('legacy_support_%s' % old_id, database, login))
            row = cr.fetchone()
            if not row:
                raise RuntimeError('Primero migra el ticket anterior %s al soporte de su instancia.' % old_id)
            support_id = row[0]
            cr.execute('''SELECT body FROM mail_message WHERE model = 'xas.tuerp.support.request'
                AND res_id = %s AND message_type IN ('comment', 'email')
                AND subtype_id = (SELECT res_id FROM ir_model_data
                    WHERE module = 'mail' AND name = 'mt_comment')''', (support_id,))
            transcript = ' '.join(' '.join(html2plaintext(body or '').split()) for (body,) in cr.fetchall())
            cr.execute('SELECT xas_body FROM xas_ai_ticket_message WHERE xas_ticket_id = %s', (old_id,))
            for (body,) in cr.fetchall():
                if ' '.join((body or '').split()) not in transcript:
                    raise RuntimeError('Falta conservar una conversación del ticket %s.' % old_id)
            # Conserva adjuntos y las entradas internas restantes del chatter.
            cr.execute("UPDATE ir_attachment SET res_model = 'xas.tuerp.support.request', res_id = %s WHERE res_model = 'xas.ai.ticket' AND res_id = %s", (support_id, old_id))
            cr.execute("UPDATE mail_message SET model = 'xas.tuerp.support.request', res_id = %s WHERE model = 'xas.ai.ticket' AND res_id = %s", (support_id, old_id))
            cr.execute("DELETE FROM mail_followers WHERE res_model = 'xas.ai.ticket' AND res_id = %s", (old_id,))
            cr.execute("SELECT to_regclass('mail_activity')")
            if cr.fetchone()[0]:
                cr.execute("UPDATE mail_activity SET res_model_id = (SELECT id FROM ir_model WHERE model = 'xas.tuerp.support.request'), res_id = %s WHERE res_model_id = (SELECT id FROM ir_model WHERE model = 'xas.ai.ticket') AND res_id = %s", (support_id, old_id))
    actions = env['ir.actions.act_window'].search([('res_model', 'in', targets)])
    menus = env['ir.ui.menu'].with_context(active_test=False).search([
        ('action', 'in', ['ir.actions.act_window,%s' % action.id for action in actions])])
    explicit_menu = env.ref('xas_as_ai_agent.tickets_menu', raise_if_not_found=False)
    (menus | explicit_menu if explicit_menu else menus).unlink()
    actions.unlink()
    env['ir.ui.view'].with_context(active_test=False).search([('model', 'in', targets)]).unlink()
    # Usa los mecanismos nativos para retirar metadatos, permisos y reglas.
    env['ir.model'].search([('model', 'in', targets)]).with_context(_force_unlink=True).unlink()
    cr.execute('DROP TABLE IF EXISTS xas_ai_ticket_message')
    cr.execute('DROP TABLE IF EXISTS xas_ai_ticket')
