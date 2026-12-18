# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
from odoo import SUPERUSER_ID, models, fields, api, _
from odoo.exceptions import UserError, ValidationError
from odoo.modules.registry import Registry
from datetime import datetime, timedelta
import logging
import requests
import xmlrpc.client

_logger = logging.getLogger(__name__)

class UserConnection(models.Model):
    _name = 'xas.user.connection'
    _description = 'Histórico de Conexiones de Usuarios'
    _order = 'xas_connection_date desc'

    @api.model
    def get_session_inactivity_minutes(self):
        """Obtiene desde la base central la política de inactividad de las sesiones."""
        admin_db = (
            self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db')
            or 'ADMIN_TU_ERP'
        ).strip()
        try:
            with Registry(admin_db).cursor() as cursor:
                admin_env = api.Environment(cursor, SUPERUSER_ID, {})
                configured_value = admin_env['ir.config_parameter'].sudo().get_param(
                    'xas_tu_erp_administrator.session_inactivity_minutes',
                    '60',
                )
                return max(int(configured_value), 1)
        except (TypeError, ValueError):
            _logger.warning(
                'El tiempo de inactividad configurado en %s no es válido; se usarán 60 minutos.',
                admin_db,
            )
            return 60
        except Exception:
            _logger.exception(
                'No fue posible consultar el tiempo de inactividad en la base %s; se usarán 60 minutos.',
                admin_db,
            )
            return 60

    # Campos básicos
    xas_user_id = fields.Many2one(
        'res.users',
        string='Usuario',
        required=True,
        ondelete='cascade'
    )

    xas_user_login = fields.Char(
        string='Login',
        related='xas_user_id.login',
        store=True,
        readonly=True
    )

    xas_connection_date = fields.Datetime(
        string='Fecha de Conexión',
        required=True,
        default=lambda self: fields.Datetime.now()
    )

    xas_ip_address = fields.Char(string='Dirección IP')

    xas_db_name = fields.Char(
        string='Base de Datos',
        required=True,
        default=lambda self: self.env.cr.dbname
    )

    # Campos para control de actividad
    xas_is_active = fields.Boolean(
        string='Activo',
        default=True,
        help='Indica si el usuario está actualmente conectado'
    )

    # Métodos del modelo
    @api.model
    def create(self, vals):
        # Registrar la conexión del usuario
        record = super(UserConnection, self).create(vals)

        # Actualizar el último login del usuario
        if record.xas_user_id:
            try:
                record.xas_user_id.write({
                    'xas_last_login_date': fields.Datetime.now(),
                    'xas_is_logged_in': True
                })
            except Exception as e:
                _logger.error(f"Error actualizando usuario: {str(e)}")

        # La base cliente reporta cada acceso al administrador central. Un fallo
        # de comunicación nunca debe impedir que el usuario termine su acceso.
        if not self._admin_deletion_rpc(
            'report_account_activity',
            [self.env.cr.dbname],
        ):
            _logger.warning(
                'No fue posible reportar la actividad de %s a Administración TU ERP.',
                self.env.cr.dbname,
            )

        # Limpiar conexiones muy antiguas para mantener la base limpia
        self._clean_old_connections()

        return record

    def write(self, vals):
        result = super(UserConnection, self).write(vals)

        # Si se marca como inactivo, actualizar el estado del usuario
        if 'xas_is_active' in vals and not vals['xas_is_active']:
            for connection in self:
                try:
                    # Verificar si el usuario tiene otras conexiones activas
                    active_connections = self.search_count([
                        ('xas_user_id', '=', connection.xas_user_id.id),
                        ('xas_is_active', '=', True),
                        ('id', '!=', connection.id)
                    ])

                    if active_connections == 0:
                        connection.xas_user_id.write({'xas_is_logged_in': False})
                except Exception as e:
                    _logger.error(f"Error actualizando estado de usuario: {str(e)}")

        return result

    @api.model
    def _clean_old_connections(self):
        """Eliminar conexiones con más de 90 días para mantener la base limpia"""
        try:
            ninety_days_ago = fields.Datetime.to_string(
                datetime.now() - timedelta(days=90)
            )

            old_connections = self.search([
                ('xas_connection_date', '<', ninety_days_ago)
            ])

            if old_connections:
                _logger.info(f"Eliminando {len(old_connections)} conexiones antiguas")
                old_connections.unlink()

        except Exception as e:
            _logger.error(f"Error limpiando conexiones antiguas: {str(e)}")

    @api.model
    def record_user_login(self, user_id, ip_address=None):
        """Registrar el login de un usuario"""
        try:
            self.create({
                'xas_user_id': user_id,
                'xas_ip_address': ip_address,
                'xas_is_active': True,
                'xas_db_name': self.env.cr.dbname
            })
            _logger.info(f"Login registrado para usuario {user_id}")
        except Exception as e:
            _logger.error(f"Error registrando login: {str(e)}")

    @api.model
    def record_user_logout(self, user_id):
        """Registrar el logout de un usuario"""
        try:
            # Buscar la última conexión activa del usuario
            active_connection = self.search([
                ('xas_user_id', '=', user_id),
                ('xas_is_active', '=', True)
            ], order='xas_connection_date desc', limit=1)

            if active_connection:
                active_connection.write({'xas_is_active': False})
                _logger.info(f"Logout registrado para usuario {user_id}")
            else:
                _logger.warning(f"No se encontró conexión activa para usuario {user_id}")

        except Exception as e:
            _logger.error(f"Error registrando logout: {str(e)}")

    @api.model
    def check_database_activity(self):
        """Verificar si la base de datos ha estado inactiva por más de 15 días"""
        try:
            # Buscar la última conexión en esta base de datos
            last_connection = self.search([
                ('xas_db_name', '=', self.env.cr.dbname)
            ], order='xas_connection_date desc', limit=1)

            if not last_connection:
                # Si no hay conexiones, verificar creación de la base
                param_model = self.env['ir.config_parameter'].sudo()
                db_creation_date = param_model.get_param(
                    'database.create_date',
                    fields.Datetime.now()
                )

                try:
                    creation_date = fields.Datetime.from_string(db_creation_date)
                    days_since_creation = (datetime.now() - creation_date).days

                    _logger.info(f"Días desde creación: {days_since_creation}")
                    return days_since_creation > 15
                except:
                    # Si no hay fecha de creación, asumir que es nueva
                    return False
            else:
                # Calcular días desde la última conexión
                last_date = fields.Datetime.from_string(last_connection.xas_connection_date)
                days_inactive = (datetime.now() - last_date).days

                _logger.info(f"Días inactivos: {days_inactive}, última conexión: {last_date}")
                return days_inactive > 15

        except Exception as e:
            _logger.error(f"Error verificando actividad de base de datos: {str(e)}")
            return False

    @api.model
    def check_inactive_databases(self):
        """Verificar todas las bases de datos inactivas"""
        try:
            _logger.info("Función check_inactive_databases llamada")
            # Esta función solo verifica la base de datos actual en esta implementación
            is_inactive = self.check_database_activity()

            if is_inactive:
                # Registrar advertencia
                self.env['ir.config_parameter'].sudo().set_param(
                    'xas_database.inactive_warning',
                    fields.Datetime.now()
                )

            return is_inactive

        except Exception as e:
            _logger.error(f"Error verificando bases inactivas: {str(e)}")
            return False

    @api.model
    def clean_inactive_databases(self):
        """Limpiar bases de datos inactivas usando el método drop de JSON-RPC"""
        try:
            _logger.info("Función clean_inactive_databases llamada")

            # Verificar si la base de datos está inactiva
            is_inactive = self.check_database_activity()

            if not is_inactive:
                _logger.info(f"Base de datos {self.env.cr.dbname} está activa, no se eliminará")
                return False

            current_db = self.env.cr.dbname
            _logger.warning(
                f"ATENCIÓN: Base de datos {current_db} inactiva por más de 15 días. "
                f"Iniciando proceso de eliminación..."
            )

            history_id = self._prepare_automatic_deletion_history(current_db)
            if not history_id:
                _logger.error(
                    'Se abortó la eliminación automática de %s porque no pudo registrarse en Admin.',
                    current_db,
                )
                return False

            # Intentar eliminar la base de datos usando el método drop de JSON-RPC
            deleted = self._delete_database_via_jsonrpc(current_db)
            self._finalize_automatic_deletion_history(history_id, deleted)

            if deleted:
                _logger.warning(f"Base de datos {current_db} eliminada exitosamente")
                return True
            else:
                _logger.error(f"No se pudo eliminar la base de datos {current_db}")
                return False

        except Exception as e:
            _logger.error(f"Error limpiando bases inactivas: {str(e)}")
            return False

    @api.model
    def _admin_deletion_rpc(self, method, args):
        """Ejecuta únicamente los métodos de auditoría configurados en la base Admin."""
        params = self.env['ir.config_parameter'].sudo()
        admin_url = (params.get_param('xas_tu_erp_base.admin_url') or '').rstrip('/')
        admin_db = params.get_param('xas_tu_erp_base.admin_db')
        admin_username = params.get_param('xas_tu_erp_base.admin_username')
        admin_password = params.get_param('xas_tu_erp_base.admin_password')
        if not all((admin_url, admin_db, admin_username, admin_password)):
            _logger.error('Falta configurar la conexión de auditoría con la base Admin TU ERP.')
            return False
        try:
            common = xmlrpc.client.ServerProxy('%s/xmlrpc/2/common' % admin_url)
            uid = common.authenticate(admin_db, admin_username, admin_password, {})
            if not uid:
                _logger.error('La base Admin rechazó las credenciales de auditoría automática.')
                return False
            models_proxy = xmlrpc.client.ServerProxy('%s/xmlrpc/2/object' % admin_url)
            return models_proxy.execute_kw(
                admin_db,
                uid,
                admin_password,
                'xas.tuerp.customer.instance',
                method,
                args,
            )
        except Exception:
            _logger.exception('Falló la comunicación de auditoría con la base Admin TU ERP.')
            return False

    @api.model
    def _admin_support_users(self, database_name):
        """Obtiene únicamente los técnicos desde la base central del mismo servidor."""
        admin_db = (
            self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db')
            or 'ADMIN_TU_ERP'
        ).strip()
        try:
            with Registry(admin_db).cursor() as cursor:
                admin_env = api.Environment(cursor, SUPERUSER_ID, {})
                return admin_env['xas.tuerp.customer.instance'].list_support_users(
                    database_name
                )
        except Exception as error:
            _logger.exception('No fue posible consultar técnicos en la base %s.', admin_db)
            raise ValidationError(
                'No fue posible consultar los técnicos en la base central %s. Detalle: %s'
                % (admin_db, str(error))
            ) from error

    @api.model
    def _admin_create_support_request(self, database_name, values):
        """Registra únicamente una solicitud de soporte en la base central."""
        admin_db = (
            self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db')
            or 'ADMIN_TU_ERP'
        ).strip()
        safe_values = {
            'support_login': (values.get('support_login') or '').strip(),
            'subject': (values.get('subject') or '').strip(),
            'description': (values.get('description') or '').strip(),
            'requested_by_name': (values.get('requested_by_name') or '').strip(),
            'requested_by_login': (values.get('requested_by_login') or '').strip(),
        }
        try:
            with Registry(admin_db).cursor() as cursor:
                admin_env = api.Environment(cursor, SUPERUSER_ID, {})
                result = admin_env['xas.tuerp.customer.instance'].request_support(
                    database_name, safe_values
                )
                cursor.commit()
                return result
        except Exception as error:
            _logger.exception('No fue posible registrar soporte en la base %s.', admin_db)
            raise ValidationError(
                'No fue posible registrar la solicitud de soporte. Detalle: %s'
                % (str(error))
            ) from error

    @api.model
    def _admin_create_checkout(self, database_name, values):
        """Solicita el Checkout Pro a la base central sin exponer sus credenciales."""
        admin_db = (
            self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db')
            or 'ADMIN_TU_ERP'
        ).strip()
        safe_values = {
            'plan_code': (values.get('plan_code') or '').strip(),
            'billing_period': (values.get('billing_period') or 'monthly').strip(),
            'payment_flow': (values.get('payment_flow') or 'checkout').strip(),
            'recurring_authorized': bool(values.get('recurring_authorized')),
            'force_new_subscription': bool(values.get('force_new_subscription')),
            'requested_by_name': (values.get('requested_by_name') or '').strip(),
            'requested_by_login': (values.get('requested_by_login') or '').strip(),
            'requested_by_email': (values.get('requested_by_email') or '').strip(),
        }
        try:
            with Registry(admin_db).cursor() as cursor:
                admin_env = api.Environment(cursor, SUPERUSER_ID, {})
                result = admin_env['xas.tuerp.customer.instance'].create_checkout_preference(
                    database_name, safe_values,
                )
                cursor.commit()
                return result
        except ValidationError:
            raise
        except Exception as error:
            _logger.exception('No fue posible iniciar Checkout Pro en la base %s.', admin_db)
            raise ValidationError(
                'No fue posible iniciar el pago con Mercado Pago. Detalle: %s' % str(error)
            ) from error

    @api.model
    def _admin_available_plans(self, database_name):
        """Consulta el catalogo comprable directamente en la base central."""
        admin_db = (
            self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db')
            or 'ADMIN_TU_ERP'
        ).strip()
        try:
            with Registry(admin_db).cursor() as cursor:
                admin_env = api.Environment(
                    cursor, SUPERUSER_ID, {'lang': self.env.user.lang or 'es_MX'},
                )
                return admin_env['xas.tuerp.customer.instance'].list_available_plans(database_name)
        except ValidationError:
            raise
        except Exception as error:
            _logger.exception('No fue posible consultar planes en la base %s.', admin_db)
            raise ValidationError(
                'No fue posible consultar los planes disponibles. Detalle: %s' % str(error)
            ) from error

    @api.model
    def _admin_cancel_subscription(self, database_name):
        """Desactiva la renovación en la base central sin quitar tiempo ya pagado."""
        admin_db = (
            self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db')
            or 'ADMIN_TU_ERP'
        ).strip()
        try:
            with Registry(admin_db).cursor() as cursor:
                admin_env = api.Environment(cursor, SUPERUSER_ID, {})
                result = admin_env['xas.tuerp.customer.instance'].cancel_automatic_renewal(
                    database_name,
                )
                cursor.commit()
                return result
        except ValidationError:
            raise
        except Exception as error:
            _logger.exception('No fue posible cancelar la renovación de %s.', database_name)
            raise ValidationError(
                'No fue posible desactivar la renovación automática. Detalle: %s' % error
            ) from error

    @api.model
    def get_current_plan(self):
        """Entrega al encabezado el nombre vigente almacenado en Administracion TU ERP."""
        admin_db = (
            self.env['ir.config_parameter'].sudo().get_param('xas_tu_erp_base.admin_db')
            or 'ADMIN_TU_ERP'
        ).strip()
        try:
            with Registry(admin_db).cursor() as cursor:
                admin_env = api.Environment(
                    cursor, SUPERUSER_ID, {'lang': self.env.user.lang or 'es_MX'},
                )
                account = admin_env['xas.tuerp.customer.instance'].get_account(self.env.cr.dbname)
                return {
                    'name': account.get('plan_name') or 'Sin plan',
                    'color': account.get('plan_color') or '#6C757D',
                    'subscription_end': account.get('subscription_end'),
                    'renewal_required': bool(account.get('renewal_required')),
                    'renewal_plan_code': account.get('renewal_plan_code'),
                    'renewal_plan_name': account.get('renewal_plan_name'),
                    'auto_renew': bool(account.get('auto_renew')),
                } if account else {'name': 'Sin plan', 'color': '#6C757D'}
        except Exception as error:
            # En local suele no existir ADMIN_TU_ERP: no spamear ERROR con traceback.
            _logger.warning(
                'No fue posible consultar el plan vigente en la base %s (%s).',
                admin_db,
                error,
            )
            return {'name': 'Sin plan', 'color': '#6C757D'}

    @api.model
    def _prepare_automatic_deletion_history(self, database_name):
        return self._admin_deletion_rpc(
            'prepare_automatic_deletion',
            [database_name, 'Base inactiva por más de 15 días.'],
        )

    @api.model
    def _finalize_automatic_deletion_history(self, history_id, deleted):
        finalized = self._admin_deletion_rpc(
            'finalize_automatic_deletion',
            [history_id, bool(deleted)],
        )
        if not finalized:
            _logger.error('El historial automático %s quedó pendiente de conciliación.', history_id)
        return bool(finalized)

    @api.model
    def sync_central_service_status(self):
        """Sincroniza suspensión y suscripción para bloquear también sesiones abiertas."""
        account = self._admin_deletion_rpc('get_account', [self.env.cr.dbname])
        if not account:
            _logger.error('No fue posible sincronizar el estado central de %s.', self.env.cr.dbname)
            return False
        state = account.get('state')
        subscription_state = account.get('xas_subscription_state')
        blocked = state in ('suspended', 'cancelled', 'error') or subscription_state in (
            'past_due', 'suspended', 'cancelled',
        )
        if state == 'suspended':
            reason = 'La instancia fue suspendida por el administrador de TU ERP.'
        elif subscription_state in ('past_due', 'suspended', 'cancelled'):
            reason = 'La suscripción no se encuentra activa. Contacta a soporte para reactivar el servicio.'
        elif state in ('cancelled', 'error'):
            reason = 'La instancia no se encuentra disponible. Contacta a soporte.'
        else:
            reason = ''
        params = self.env['ir.config_parameter'].sudo()
        params.set_param('xas_tu_erp_base.service_blocked', blocked)
        params.set_param('xas_tu_erp_base.service_block_reason', reason)
        params.set_param('xas_tu_erp_base.central_state', state or '')
        params.set_param('xas_tu_erp_base.central_subscription_state', subscription_state or '')
        params.set_param('xas_tu_erp_base.plan_code', account.get('plan_code') or '')
        params.set_param('xas_tu_erp_base.plan_name', account.get('plan_name') or 'Sin plan')
        params.set_param('xas_tu_erp_base.ads_removed', bool(account.get('xas_ads_removed')))
        params.set_param('xas_tu_erp_base.subscription_end', account.get('subscription_end') or '')
        return True

    def _delete_database_via_jsonrpc(self, db_name):
        """Eliminar base de datos usando el método drop de JSON-RPC"""
        try:
            import requests
            import json

            # Configuración del servidor Odoo
            # NOTA: Este debe ser el servidor maestro con acceso a todas las bases
            # Esta operación es interna al servidor; no debe salir por la URL
            # pública ni volver a exponer la IP en enlaces para el usuario.
            server_url = "http://127.0.0.1:19069/"
            master_password = "admin_test_19"  # Master password del servidor Odoo

            # Evitar eliminación de bases importantes/protegidas
            protected_databases = ['postgres', 'template0', 'template1']
            if db_name in protected_databases:
                _logger.error(f"Base de datos {db_name} está protegida, no se puede eliminar")
                return False

            # URL del endpoint JSON-RPC
            json_rpc_url = f"{server_url}/jsonrpc"

            # Payload para el método drop
            payload = {
                "jsonrpc": "2.0",
                "method": "call",
                "params": {
                    "service": "db",
                    "method": "drop",
                    "args": [master_password, db_name]
                },
                "id": 1
            }

            # Headers
            headers = {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            }

            # Realizar la solicitud
            response = requests.post(json_rpc_url, json=payload, headers=headers, timeout=30)

            if response.status_code == 200:
                result = response.json()

                # Verificar si hubo error en la respuesta
                if 'error' in result:
                    _logger.error(f"Error en JSON-RPC response: {result['error']}")
                    return False

                # El método drop devuelve True si tuvo éxito
                if result.get('result') is True:
                    _logger.info(f"Método drop ejecutado exitosamente para {db_name}")
                    return True
                else:
                    _logger.error(f"Método drop falló para {db_name}. Respuesta: {result}")
                    return False
            else:
                _logger.error(f"Error HTTP {response.status_code}: {response.text}")
                return False

        except ImportError:
            _logger.error("Biblioteca 'requests' no instalada. Instala con: pip install requests")
            return False
        except requests.exceptions.ConnectionError:
            _logger.error("No se puede conectar al servidor Odoo")
            return False
        except requests.exceptions.Timeout:
            _logger.error("Timeout al conectar con el servidor Odoo")
            return False
        except Exception as e:
            _logger.error(f"Error en JSON-RPC: {str(e)}")
            return False
