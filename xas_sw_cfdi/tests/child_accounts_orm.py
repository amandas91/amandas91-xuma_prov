"""Prueba ORM aislada: ejecutar con odoo-bin shell, nunca contra SW real."""
import base64
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4


def run(env):
    assert env.cr.dbname.startswith('CODEX_TEST_SW_CHILD'), 'Usa una base temporal dedicada'
    env.cr.execute('TRUNCATE xas_sw_child_account, xas_sw_stamp, xas_sw_wallet, xas_sw_ledger, xas_sw_stock RESTART IDENTITY CASCADE')
    env.invalidate_all()
    params = env['ir.config_parameter'].sudo()
    params.set_param('xas_sw_cfdi.central_db', env.cr.dbname)
    params.set_param('xas_sw_cfdi.child_mailbox', 'cuentas@example.invalid')
    params.set_param('xas_sw_cfdi.test.token', 'padre-pruebas')
    params.set_param('xas_sw_cfdi.production.token', 'padre-produccion')
    params.set_param('xas_sw_cfdi.environment', 'test')
    env.cr.commit()
    broker = env['xas.sw.broker'].with_context(xas_sw_issuer_name='Empresa de prueba', xas_sw_issuer_email='cliente@example.invalid')
    Child = type(env['xas.sw.child.account'])
    users, tokens, balances, calls = {}, {}, {}, []
    lose_creation = [False]
    lose_funding = [False]
    def request(method, url, **kwargs):
        calls.append((method, url))
        body, query = kwargs.get('json') or {}, kwargs.get('params') or {}
        prefix = 'test' if '.test.' in url else 'production'
        if url.endswith('/v2/security/authenticate'):
            user = users[(prefix, body['user'])]
            assert body['password'] == user['password']
            token = 'hija-' + user['idUser']
            tokens[token] = user['idUser']
            data = {'token': token, 'expires_in': int(datetime.now(timezone.utc).timestamp()) + 7200}
        else:
            assert kwargs['headers']['Authorization'] == 'Bearer ' + ('padre-pruebas' if prefix == 'test' else 'padre-produccion')
            assert kwargs['allow_redirects'] is False
            if url.endswith('/dealers/users') and method == 'GET':
                data = [u for (e, email), u in users.items() if e == prefix and email == query['Email'] and u['taxId'] == query['TaxId']]
                data = [{k:v for k,v in u.items() if k != 'password'} for u in data]
            elif url.endswith('/dealers/users') and method == 'POST':
                assert body['stamps'] == 0 and body['isUnlimited'] is False
                assert 8 <= len(body['password']) <= 30
                assert (prefix, body['email']) not in users
                data = dict(body, idUser=str(uuid4()), profile=3, isAdmin=False, isActive=True)
                users[(prefix, body['email'])] = data
                balances[data['idUser']] = 0
                if lose_creation[0]:
                    lose_creation[0] = False
                    import requests
                    raise requests.Timeout('Respuesta perdida con datos sensibles que no deben mostrarse')
            elif '/balance/users/' in url:
                uid = url.rsplit('/',1)[-1]
                data = {'idUser':uid, 'stampsBalance':balances[uid], 'isUnlimited':False}
            elif url.endswith('/stamps'):
                uid = url.split('/')[-2]
                balances[uid] += body['stamps']
                data = balances[uid]
                if lose_funding[0]:
                    lose_funding[0] = False
                    import requests
                    raise requests.Timeout('Respuesta de abono perdida')
            else:
                raise AssertionError('Llamada externa no prevista: ' + url)
        return SimpleNamespace(raise_for_status=lambda:None, json=lambda:{'status':'success','data':data})

    def expect_error(callback):
        from odoo.exceptions import UserError
        try:
            callback()
        except UserError as error:
            assert 'sensibles' not in str(error)
        else:
            raise AssertionError('Se esperaba bloqueo')

    with patch('odoo.addons.xas_sw_cfdi.models.child_account.requests.request', side_effect=request):
        result = broker._provision(env.cr.dbname, 'EKU9003173C9')
        assert result['state'] == 'ready' and result['balance'] == 0
        wallet = broker._wallet(env.cr.dbname,'EKU9003173C9')
        child = env['xas.sw.child.account'].search([('xas_wallet_id','=',wallet.id)])
        assert len(child) == 1
        assert child.xas_email.startswith('cliente+') and child.xas_email.endswith('@example.invalid')
        count = len(users)
        broker._provision(env.cr.dbname, 'EKU9003173C9')
        assert len(users) == count
        assert child.xas_password_cipher != child._decrypt(child.xas_password_cipher)
        a = child._service()
        auth_calls = len([x for x in calls if x[1].endswith('authenticate')])
        b = child._service()
        assert a.pac_token == b.pac_token and a.pac_token in tokens
        assert auth_calls == len([x for x in calls if x[1].endswith('authenticate')])
        assert not a.user and not a.password
        print('ALTA_IDEMPOTENTE_CIFRADO_TOKEN_CACHE_OK')

        lose_creation[0] = True
        expect_error(lambda:broker._provision(env.cr.dbname,'XIA190128J61'))
        env.cr.rollback()
        count = len(users)
        broker._provision(env.cr.dbname,'XIA190128J61')
        assert len(users) == count
        print('ALTA_TIMEOUT_SIN_DUPLICADOS_OK')

        params.set_param('xas_sw_cfdi.environment','production')
        broker._provision(env.cr.dbname,'EKU9003173C9')
        production_child = env['xas.sw.child.account'].search([('xas_rfc','=','EKU9003173C9'),('xas_environment','=','production')])
        assert production_child != child and production_child.xas_user_id != child.xas_user_id
        params.set_param('xas_sw_cfdi.environment','test')
        print('AISLAMIENTO_AMBIENTES_OK')

        stock=env['xas.sw.stock']._locked('test')
        stock._change(xas_purchased=10)
        wallet._move('prueba-credito','credit',5,'Prueba')
        env.cr.commit()
        lose_funding[0] = True
        expect_error(child._ensure_stamp_balance)
        env.cr.rollback()
        funding_calls = len([x for x in calls if x[1].endswith('/stamps')])
        child.invalidate_recordset()
        assert child.xas_funding_pending
        child._ensure_stamp_balance()
        assert not child.xas_funding_pending
        assert funding_calls == len([x for x in calls if x[1].endswith('/stamps')])
        print('ABONO_TIMEOUT_SIN_DOBLE_TRANSFERENCIA_OK')

        from odoo.addons.xas_sw_cfdi.models import broker as module
        issued_uuid = str(uuid4()).upper()
        xml = ('<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Sello="sello">'
            '<cfdi:Emisor Rfc="EKU9003173C9"/><cfdi:Complemento>'
            '<t:TimbreFiscalDigital xmlns:t="http://www.sat.gob.mx/TimbreFiscalDigital" UUID="%s" SelloCFD="sello"/>'
            '</cfdi:Complemento></cfdi:Comprobante>' % issued_uuid).encode()
        def build_pac(service):
            token = service.pac_token
            assert token in tokens and token != 'padre-pruebas'
            def stamp(*args,**kwargs):
                uid=tokens[token]
                assert uid == child.xas_user_id and balances[uid] > 0
                balances[uid] -= 1
                return object()
            return SimpleNamespace(stamp=stamp)
        with patch.object(module,'xml_identity',return_value=('EKU9003173C9','sello','huella')), \
                patch.object(module.CFDI,'from_string',return_value=object()), \
                patch.object(module.pac_registry,'build_pac',side_effect=build_pac), \
                patch.object(module.cfdi_normalize,'normalize_pac_document',return_value={'xml':xml}), \
                patch.object(module,'safe_pac_error',side_effect=lambda error: type(error).__name__ + ': ' + str(error)):
            result=broker._stamp(env.cr.dbname,'EKU9003173C9','prueba-1','Empresa',b'xml',True)
            assert result.get('uuid') == issued_uuid, result
            result2=broker._stamp(env.cr.dbname,'EKU9003173C9','prueba-1','Empresa',b'xml',True)
            assert result2['uuid'] == issued_uuid
        job=env['xas.sw.stamp'].search([('xas_key','=','prueba-1')])
        assert job.xas_child_account_id == child and wallet.xas_consumed == 1 and wallet.xas_reserved == 0
        assert broker._service(stamp=job).pac_token in tokens
        legacy=env['xas.sw.stamp']._create_internal({'xas_key':'historico','xas_wallet_id':wallet.id,
            'xas_digest':'h','xas_seal':'s','xas_state':'done','xas_xml':base64.b64encode(xml)})
        assert broker._service(stamp=legacy).pac_token == 'padre-pruebas'
        params.set_param('xas_sw_cfdi.test.legacy_parent_token','padre-historico')
        assert broker._service(stamp=legacy).pac_token == 'padre-historico'
        params.set_param('xas_sw_cfdi.test.legacy_parent_token','')
        params.set_param('xas_sw_cfdi.environment','production')
        assert broker._owned_stamp(env.cr.dbname,'EKU9003173C9',issued_uuid) == job
        assert broker._service(stamp=job).sandbox_mode
        params.set_param('xas_sw_cfdi.environment','test')
        print('TIMBRADO_HIJA_CONSUMO_REINTENTO_HISTORICO_OK')

        original=wallet.xas_balance
        wallet._write_internal({'xas_balance':0})
        calls_before=len(calls)
        expect_error(child._ensure_stamp_balance)
        assert len(calls)==calls_before
        wallet._write_internal({'xas_balance':original})
        child._write_internal({'xas_funding_pending':True})
        expect_error(child._ensure_stamp_balance)
        assert funding_calls == len([x for x in calls if x[1].endswith('/stamps')])
        print('SIN_SALDO_Y_ABONO_INCIERTO_BLOQUEADOS_OK')
        # El bloqueo de sesión se libera al terminar, incluso con commits.
        from odoo.modules.registry import Registry
        from odoo.addons.xas_sw_cfdi.models.child_account import account_lock
        identity='%s:%s:test' % (env.cr.dbname,'EKU9003173C9')
        with account_lock(env,identity):
            env.cr.commit()
            with Registry(env.cr.dbname).cursor() as cursor:
                cursor.execute('SELECT pg_try_advisory_lock(hashtext(%s))',('sw-child:'+identity,))
                assert cursor.fetchone()[0] is False
        with Registry(env.cr.dbname).cursor() as cursor:
            cursor.execute('SELECT pg_try_advisory_lock(hashtext(%s))',('sw-child:'+identity,))
            assert cursor.fetchone()[0] is True
            cursor.execute('SELECT pg_advisory_unlock(hashtext(%s))',('sw-child:'+identity,))
        print('BLOQUEO_CONCURRENTE_DURANTE_COMMIT_OK')
        previous_count = len(users)
        restored = broker._provision(env.cr.dbname,'EKU9003173C9')
        assert restored['balance'] == wallet.xas_balance
        assert restored['consumed'] == wallet.xas_consumed
        assert len(users) == previous_count
        alternate = broker._provision(env.cr.dbname,'XIA190128J61')
        assert alternate['balance'] == 0 and alternate['consumed'] == 0
        print('CAMBIO_RFC_RECUPERA_SALDO_SIN_TRASPASAR_TIMBRES_OK')
        if 'xas.tuerp.certificate.setup.wizard' in env:
            from odoo.addons.xas_tu_erp_base.wizard.certificate_setup_wizard import CertificateSetupWizard
            params.set_param('xas_sw_cfdi.enabled','True')
            action = env.user.action_open_sw_certificate_setup()
            reopened = env['xas.tuerp.certificate.setup.wizard'].browse(action['res_id'])
            assert reopened.vat == env.company.vat
            current = env['l10n_mx_cfdi.issuer'].search([
                ('company_id','=',env.company.id),('vat','=',env.company.vat)],limit=1)
            if current:
                assert reopened.certificate_file == current.certificate_file
                assert reopened.key_file == current.key_file
            previous_vat = env.company.vat
            env.company.vat = 'XEXX010101000'
            other_action = env.user.action_open_sw_certificate_setup()
            other = env['xas.tuerp.certificate.setup.wizard'].browse(other_action['res_id'])
            assert other.vat == 'XEXX010101000'
            assert not other.certificate_file and not other.key_file
            env.company.vat = previous_vat
            from odoo.exceptions import AccessError
            try:
                env.user.with_user(env.ref('base.public_user')).action_open_sw_certificate_setup()
            except AccessError:
                pass
            else:
                raise AssertionError('Un usuario sin permisos abrió el asistente CSD')
            print('PREFERENCIAS_ABRIR_DATOS_RFC_ACTUAL_Y_PERMISOS_OK')

            with patch.object(CertificateSetupWizard,'action_finish',return_value={'tag':'reload'}), \
                    patch.object(type(env['xas.sw.client']),'_call',return_value={'state':'ready'}) as provision:
                env['xas.tuerp.certificate.setup.wizard'].new({}).action_finish()
                provision.assert_called_once_with('provision',env.company)
                assert params.get_param('xas_sw_cfdi.demo_mode') == 'True'
            from odoo.exceptions import UserError
            with patch.object(CertificateSetupWizard,'action_finish',return_value={'tag':'reload'}), \
                    patch.object(type(env['xas.sw.client']),'_call',side_effect=UserError('Fallo remoto')):
                notice = env['xas.tuerp.certificate.setup.wizard'].new({}).action_finish()
                assert notice['tag'] == 'display_notification'
                assert notice['params']['next'] == {'tag':'reload'}
                assert 'Fallo remoto' not in notice['params']['message']
            print('ASISTENTE_CSD_ALTA_AUTOMATICA_Y_FALLO_RECUPERABLE_OK')
    print('SW_CHILD_ACCOUNTS_ORM_OK_NO_EXTERNAL_CALLS')


if 'env' in globals():
    run(env)
