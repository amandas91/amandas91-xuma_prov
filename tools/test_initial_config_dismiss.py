# Coder: Giovany Villarreal (giv@analytica.space)
assert env.cr.dbname == 'xas_selector_test_client'
params = env['ir.config_parameter'].sudo()
model = env['initial.config.wizard']
for route in ('x', 'cancel', 'finish'):
    params.set_param('xas_tu_erp_base.config_inicial_done', False)
    params.set_param('xas_tu_erp_base.config_inicial_dismissed', False)
    # Utilizar las claves reales del modelo, no asumir su nombre.
    params.set_param(model._CONFIG_DISMISSED_PARAM, False)
    assert not model.check_config_done()
    if route == 'x':
        model.action_dismiss()
    elif route == 'cancel':
        model.create({}).action_cancel()
    else:
        model.create({})._finish_configuration()
    env.invalidate_all()
    assert model.check_config_done(), route
    model.search([]).unlink()
    assert model.check_config_done(), 'La eliminación de transitorios reabrió el asistente'
env['ir.qweb']._generate_asset_links('web.assets_web', css=True, js=True)
env.cr.rollback()
print('INITIAL_CONFIG_PERSISTENCE_AND_ASSETS_OK')
