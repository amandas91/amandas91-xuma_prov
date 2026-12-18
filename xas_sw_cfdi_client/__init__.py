from . import models
from . import controllers


def post_init_hook(env):
    env['l10n_mx_cfdi.cfdi_service']._sw_normalize_providers()


def pre_init_hook(env):
    """Transfiere XMLIDs antes de retirar las antiguas definiciones centrales."""
    names = ('certificate_wizard_view', 'purchase_form', 'action_purchase', 'menu_purchase',
             'menu_purchase_account', 'purchase_company_rule', 'access_sw_purchase',
             'access_sw_purchase_admin', 'purchase_demo', 'invoice_demo')
    env.cr.execute("""
        UPDATE ir_model_data SET module='xas_sw_cfdi_client'
        WHERE module='xas_sw_cfdi' AND (
            name IN %s OR name IN ('model_xas_sw_client', 'model_xas_sw_purchase_wizard')
            OR name LIKE 'field_xas_sw_purchase_wizard__%%'
            OR name LIKE 'field_xas_sw_client__%%'
            OR name IN ('field_xas_tuerp_certificate_setup_wizard__xas_sw_managed',
                        'field_account_move__xas_sw_demo', 'field_account_move__xas_sw_demo_origin'))
    """, (names,))
