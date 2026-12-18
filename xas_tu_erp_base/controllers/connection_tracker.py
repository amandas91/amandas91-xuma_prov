# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
import json
import logging
from datetime import datetime
from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

class ConnectionTracker(http.Controller):
    
    @http.route('/xas/connection/stats', type='http', auth="user")
    def get_connection_stats(self, **kw):
        """Obtener estadísticas de conexiones"""
        try:
            user_conn_model = request.env['xas.user.connection'].sudo()
            
            # Estadísticas básicas
            total_connections = user_conn_model.search_count([])
            active_connections = user_conn_model.search_count([
                ('xas_is_active', '=', True)
            ])
            
            # Conexiones de hoy
            today = datetime.now().date()
            today_connections = user_conn_model.search_count([
                ('xas_connection_date', '>=', today.strftime('%Y-%m-%d 00:00:00'))
            ])
            
            # Últimas 5 conexiones
            recent_connections = user_conn_model.search_read(
                [], 
                ['xas_user_id', 'xas_connection_date', 'xas_ip_address', 'xas_is_active'],
                limit=5,
                order='xas_connection_date desc'
            )
            
            stats = {
                'total_connections': total_connections,
                'active_connections': active_connections,
                'today_connections': today_connections,
                'recent_connections': recent_connections,
                'db_name': request.env.cr.dbname,
                'server_time': datetime.now().isoformat(),
                'status': 'success'
            }
            
            return request.make_response(
                json.dumps(stats, default=str),
                headers=[('Content-Type', 'application/json')]
            )
            
        except Exception as e:
            _logger.error(f"Error obteniendo estadísticas: {str(e)}")
            error_response = {
                'status': 'error',
                'error': str(e),
                'message': 'Error obteniendo estadísticas de conexiones'
            }
            return request.make_response(
                json.dumps(error_response),
                headers=[('Content-Type', 'application/json')],
                status=500
            )
    
    @http.route('/xas/check_activity', type='http', auth="user")
    def check_activity_status(self, **kw):
        """Verificar estado de actividad de la base de datos"""
        try:
            user_conn_model = request.env['xas.user.connection'].sudo()
            is_inactive = user_conn_model.check_database_activity()
            
            response = {
                'status': 'success',
                'is_inactive': is_inactive,
                'warning': is_inactive,
                'message': 'Base de datos inactiva por más de 15 días' if is_inactive else 'Base de datos activa',
                'check_time': datetime.now().isoformat(),
                'db_name': request.env.cr.dbname
            }
            
            return request.make_response(
                json.dumps(response, default=str),
                headers=[('Content-Type', 'application/json')]
            )
            
        except Exception as e:
            _logger.error(f"Error verificando actividad: {str(e)}")
            error_response = {
                'status': 'error',
                'error': str(e),
                'message': 'Error verificando actividad de la base de datos'
            }
            return request.make_response(
                json.dumps(error_response),
                headers=[('Content-Type', 'application/json')],
                status=500
            )
    
    @http.route('/xas/test', type='http', auth="none")
    def test_endpoint(self, **kw):
        """Endpoint de prueba"""
        return request.make_response(
            json.dumps({
                'status': 'ok',
                'module': 'xas_tu_erp_base',
                'version': '19.0.0.2',
                'timestamp': datetime.now().isoformat()
            }),
            headers=[('Content-Type', 'application/json')]
        )