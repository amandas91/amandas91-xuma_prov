from odoo import api, SUPERUSER_ID
from odoo.addons.xas_app_credits import seed_example_packages


def migrate(cr, version):
    seed_example_packages(api.Environment(cr, SUPERUSER_ID, {}))
