"""Sólo clon: visibilidad de importación completa, nunca capturas por fila."""
from types import SimpleNamespace
assert env.cr.dbname.startswith('xas_knowledge_test_')
try:
    source = env['xas.ai.source'].create({'name': 'Prueba importación completa', 'xas_content': 'Sin cambios'})
    values = dict(name=source._recording_name(), xas_recording_mode=True, xas_recording_single_step=False,
        step_ids=[1], xas_recording_signature=source._recording_snapshot())
    assert source._is_current_full_recording(SimpleNamespace(**values))
    for changes in ({'step_ids': []}, {'xas_recording_single_step': True},
            {'xas_recording_signature': 'obsoleta'}, {'name': 'otro_usuario'}, {'xas_recording_mode': False}):
        assert not source._is_current_full_recording(SimpleNamespace(**dict(values, **changes)))
    assert not source._is_current_full_recording(False)
    source.write({'xas_content': 'Cambió la solución'})
    assert not source._is_current_full_recording(SimpleNamespace(**values))
    print('FULL_IMPORT_ONLY_FOR_SAVED_CURRENT_COMPLETE_RECORDING_OK')
finally:
    env.cr.rollback()
