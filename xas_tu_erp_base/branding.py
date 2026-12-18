# -*- coding: utf-8 -*-

BRAND_NAME = 'TU ERP'
CHATBOOT_NAME = 'ChatBoot'
BRAND_PARAMETER = 'xas_tu_erp_base.brand_name'
DOCUMENTATION_URL_PARAMETER = 'xas_tu_erp_base.documentation_url'
DEFAULT_DOCUMENTATION_URL = 'https://www.analytica.space/contactus'


def _normalize_brand(value):
    value = (value or '').strip()
    return BRAND_NAME if not value or value.lower() == 'odoo' else value


def get_brand_name(env=None):
    """Return the configured product name without exposing the Odoo fallback."""
    if env is None:
        return BRAND_NAME
    parameters = env['ir.config_parameter'].sudo()
    return _normalize_brand(
        parameters.get_param(BRAND_PARAMETER)
        or parameters.get_param('web.web_app_name')
    )


def get_documentation_url(env=None):
    """URL for Settings help (?) icons; replace Odoo docs with support contact."""
    if env is None:
        return DEFAULT_DOCUMENTATION_URL
    value = (
        env['ir.config_parameter'].sudo().get_param(DOCUMENTATION_URL_PARAMETER) or ''
    ).strip()
    return value or DEFAULT_DOCUMENTATION_URL


def sync_brand_parameters(env):
    """Keep the TU ERP parameter and Odoo's web-app parameter synchronized."""
    brand = get_brand_name(env)
    parameters = env['ir.config_parameter'].sudo()
    parameters.set_param(BRAND_PARAMETER, brand)
    parameters.set_param('web.web_app_name', brand)
    return brand
