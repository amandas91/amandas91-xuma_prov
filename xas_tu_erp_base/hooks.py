# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################
import base64
import logging
import re

from odoo import SUPERUSER_ID
from odoo.tools.misc import file_open

from .branding import sync_brand_parameters

_logger = logging.getLogger(__name__)

CUSTOMER_DOMAIN = 'analyticaspace.online'
LOGIN_APP_URL = 'https://analyticaspace.online'


def _configure_external_login(env):
    """Vincula el acceso y cierre de sesión de la base con Login App."""
    parameters = env['ir.config_parameter'].sudo()
    parameters.set_param('xas_tu_erp_base.enforce_external_login', True)
    parameters.set_param('xas_tu_erp_base.login_url', LOGIN_APP_URL)


def _configure_public_base_url(env):
    """Fija el origen público de la base para enlaces y códigos QR."""
    database_name = (env.cr.dbname or '').strip().lower()
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', database_name):
        _logger.warning(
            "No se configuró web.base.url porque %s no es una etiqueta DNS válida.",
            database_name,
        )
        return False

    parameters = env['ir.config_parameter'].sudo()
    public_url = 'https://%s.%s' % (database_name, CUSTOMER_DOMAIN)
    parameters.set_param('web.base.url', public_url)
    parameters.set_param('web.base.url.freeze', True)
    _logger.info("URL pública de la base configurada como %s", public_url)
    return public_url


def _configure_mxn_currency(env):
    """Configura MXN como moneda base mientras no existan apuntes contables."""
    currency = env['res.currency'].with_context(active_test=False).search(
        [('name', '=', 'MXN')],
        limit=1,
    )
    if not currency:
        return
    if not currency.active:
        currency.active = True

    companies = env['res.company'].sudo().search([])
    for company in companies:
        if company.currency_id != currency and not company.root_id._existing_accounting():
            company.currency_id = currency
        if company.currency_id != currency:
            continue
        # La primera lista creada antes del hook conserva USD si sólo se
        # cambia res.company. No modificar listas USD que se añadan después.
        if not env['sale.order'].sudo().search_count([('company_id', '=', company.id)]):
            initial_pricelist = env['product.pricelist'].sudo().search([
                ('company_id', 'in', (False, company.id)),
            ], order='id', limit=1)
            if initial_pricelist and initial_pricelist.currency_id != currency:
                initial_pricelist.currency_id = currency
        orders = env['sale.order'].sudo().search([
            ('company_id', '=', company.id),
            ('pricelist_id', '=', False),
        ])
        orders._compute_currency_id()


def _configure_mexican_company_defaults(env, existing=False):
    """Fija México y español mexicano sólo en la compañía inicial sin configurar."""
    mexico = env.ref('base.mx')
    united_states = env.ref('base.us')
    companies = env['res.company'].sudo().search([])
    for company in companies:
        if existing and company.name != 'My Company':
            continue
        if company.country_id and company.country_id != united_states:
            continue
        if any((company.vat, company.street, company.street2, company.city,
                company.state_id, company.zip)):
            continue
        company.country_id = mexico

    if not existing:
        language = env['res.lang'].sudo()._activate_lang('es_MX')
        administrator = env.ref('base.user_admin', raise_if_not_found=False)
        if language and administrator:
            administrator.sudo().lang = 'es_MX'


def _apply_analytica_company_logo(env):
    """Reemplaza el logo de compañía (Odoo) por Analytica Space."""
    try:
        with file_open('xas_tu_erp_base/static/img/xuma-logo-oscuro-fondo.png', 'rb') as logo_file:
            logo_b64 = base64.b64encode(logo_file.read())
        companies = env['res.company'].sudo().search([])
        if companies:
            companies.write({'logo': logo_b64})
            _logger.info("Logo Analytica aplicado a %s compañía(s)", len(companies))
        brand = sync_brand_parameters(env)
        _logger.info("Marca de producto sincronizada: %s", brand)
    except Exception:
        _logger.warning("No se pudo aplicar el logo Analytica", exc_info=True)


def _archive_default_card_methods(env):
    """Desvincula la tarjeta genérica del POS sin borrar pagos históricos."""
    pos_payment_method = env['pos.payment.method'].with_user(SUPERUSER_ID)
    card_methods = pos_payment_method.search([
        ('name', 'in', ('Card', 'Tarjeta')),
        ('use_payment_terminal', 'in', (False, '')),
    ])
    if card_methods:
        configs = env['pos.config'].with_user(SUPERUSER_ID).search([
            ('payment_method_ids', 'in', card_methods.ids),
        ])
        for config in configs:
            config.with_context(bypass_payment_method_ids_forbidden_change=True).write({
                'payment_method_ids': [(3, method.id) for method in card_methods if method in config.payment_method_ids],
            })
        card_methods.write({'active': False})


def _disable_customer_account_method(env):
    """Desactiva métodos no usados y configura los valores iniciales de TU ERP."""
    pos_payment_method = env['pos.payment.method'].with_user(SUPERUSER_ID)

    methods = pos_payment_method.search([
        ('name', 'ilike', 'Cuenta de cliente'),
    ])

    if methods:
        methods.write({'active': False})

    _archive_default_card_methods(env)

    pos_payment_method._ensure_mercado_pago_methods()
    _configure_mexican_company_defaults(env)
    _configure_mxn_currency(env)
    _apply_analytica_company_logo(env)
    _configure_public_base_url(env)
    _configure_external_login(env)
