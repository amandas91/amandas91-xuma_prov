# Coder: Giovany Villarreal (giv@analytica.space)
import json
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class SourceReviewWizard(models.TransientModel):
    _name = 'xas.ai.source.review.wizard'
    _description = 'Decisión sobre conocimiento similar'

    xas_source_id = fields.Many2one('xas.ai.source', required=True, readonly=True, string='Registro a aprobar')
    xas_similar_ids = fields.Many2many('xas.ai.source', readonly=True, string='Registros similares', context={'active_test': False})
    xas_similar_display_ids = fields.Many2many('xas.ai.source', compute='_compute_similar_display',
        string='Coincidencias ordenadas', context={'active_test': False})
    xas_snapshot = fields.Text(required=True, readonly=True)
    xas_decision = fields.Selection([('keep', 'Conservar los otros registros'),
        ('delete', 'Eliminar los otros registros')], default='keep', required=True, string='¿Qué deseas hacer?')

    @api.depends('xas_source_id', 'xas_similar_ids')
    def _compute_similar_display(self):
        for wizard in self:
            wizard.xas_similar_display_ids = wizard.xas_similar_ids.sorted(
                key=lambda record: (-wizard.xas_source_id._similarity_details(record)[0], record.id))

    @api.readonly
    def web_read(self, specification):
        if 'xas_similar_display_ids' in specification:
            values = []
            for wizard in self:
                current = dict(specification)
                related = dict(specification['xas_similar_display_ids'])
                related.pop('order', None)
                related['context'] = dict(related.get('context') or {},
                    xas_similarity_source_id=wizard.xas_source_id.id)
                current['xas_similar_display_ids'] = related
                values.extend(super(SourceReviewWizard, wizard).web_read(current))
            return values
        return super().web_read(specification)

    def action_confirm(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Sólo el administrador puede revisar la base de conocimiento.')
        source = self.xas_source_id.exists()
        if not source:
            raise UserError('El registro ya no existe. Cierra la ventana y vuelve a revisar.')
        source.check_access('write')
        # No se permite cambiar el destino ni eliminar registros que no fueron mostrados.
        snapshots = json.loads(self.xas_snapshot)
        records = source | self.xas_similar_ids.with_context(active_test=False)
        records.check_access('read')
        if {str(record.id) for record in records} != set(snapshots):
            raise UserError('Cambió la lista de registros. Cierra la ventana y vuelve a aprobar.')
        # Bloquea las filas durante la confirmación para evitar aprobar o borrar contenido cambiado.
        self.env.cr.execute('SELECT id FROM xas_ai_source WHERE id = ANY(%s) ORDER BY id FOR UPDATE',
                            (records.ids,))
        records.invalidate_recordset()
        current = source._find_similar()
        if set(current.ids) != set(self.xas_similar_ids.ids) or any(
                record._review_signature() != snapshots[str(record.id)] for record in records):
            raise UserError('Los registros cambiaron mientras los revisabas. Cierra la ventana y vuelve a aprobar.')
        if self.xas_decision == 'delete':
            self.xas_similar_ids.check_access('unlink')
        source._review('approved')
        if self.xas_decision == 'delete':
            self.xas_similar_ids.unlink()
        return {'type': 'ir.actions.act_window_close'}

    def write(self, vals):
        if {'xas_source_id', 'xas_similar_ids', 'xas_similar_display_ids', 'xas_snapshot'} & vals.keys():
            raise AccessError('La lista de revisión no se puede modificar. Abre una nueva revisión.')
        return super().write(vals)
