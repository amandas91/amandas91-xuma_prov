# Coder: Giovany Villarreal (giv@analytica.space)
# Ejecutar con odoo-bin shell únicamente en una copia de prueba.
from unittest.mock import patch
from types import SimpleNamespace
from zipfile import ZipFile
from odoo.service import db as database_service
from odoo.addons.xas_tu_erp_administrator.controllers import database_backup
from odoo.exceptions import AccessError, UserError

assert 'test' in env.cr.dbname, 'Ejecuta esta prueba en una copia, nunca en producción.'
Instance = env['xas.tuerp.customer.instance']
instance = Instance.search([('xas_database_name', '!=', False)], limit=1)
assert instance, 'La copia necesita una instancia registrada.'
admin = env.ref('base.user_admin')
with patch.object(type(instance), '_check_database_backup_access', return_value=None):
    action = instance.with_user(admin).action_download_database_backup()
assert action['target'] == 'download'
assert action['url'] == '/tu-erp/admin/instances/%s/backup' % instance.id
restricted = env['res.users'].create({
    'name': 'Prueba respaldo sin privilegios', 'login': 'xas_backup_test_restricted',
    'group_ids': [(6, 0, [env.ref('base.group_user').id])],
})
try:
    instance.with_user(restricted).action_download_database_backup()
except AccessError:
    pass
else:
    raise AssertionError('Un usuario sin administración pudo solicitar un respaldo.')
with patch('odoo.addons.xas_tu_erp_administrator.models.customer_instance.managed_database_exists', return_value=False):
    try:
        instance.with_user(admin)._check_database_backup_access()
    except UserError:
        pass
    else:
        raise AssertionError('Se permitió respaldar una base inexistente.')
env.cr.rollback()
print('DATABASE_BACKUP_ACCESS_OK')

# Genera realmente un ZIP nativo de la copia y verifica su descarga HTTP.
backup = database_service.dump_db(env.cr.dbname, None, 'zip', True)
with ZipFile(backup) as archive:
    assert {'dump.sql', 'manifest.json'} <= set(archive.namelist())
backup.seek(0)
http_request = SimpleNamespace(env=env(user=admin.id), httprequest=SimpleNamespace(environ={}))
with patch.object(database_backup, 'request', http_request), \
     patch.object(type(instance), '_check_database_backup_access', return_value=None), \
     patch.object(database_backup.database_service, 'dump_db', return_value=backup):
    response = database_backup.TuErpDatabaseBackup().download_backup(instance.id)
    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'
    assert '.zip' in response.headers['Content-Disposition']
    assert next(iter(response.response)).startswith(b'PK')
    response.close()
assert backup.closed
print('DATABASE_BACKUP_NATIVE_ZIP_HTTP_OK')
