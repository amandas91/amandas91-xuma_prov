/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { Chrome } from "@point_of_sale/app/pos_app";
import { LicenseBanner } from "@xas_tu_erp_base/js/license_banner";

patch(Chrome, {
    components: {
        ...Chrome.components,
        LicenseBanner,
    },
});
