/** @odoo-module **/

import { registry } from "@web/core/registry";
import { getBrandName } from "@xas_tu_erp_base/js/branding";
import { session } from "@web/session";

/**
 * Mantiene la marca en el título del navegador.
 * El nombre sale de session.tuerp_brand_name (ICP).
 */
const tuErpBrandingService = {
    dependencies: ["title"],
    start(env, { title }) {
        if (!session.tuerp_native_support) {
            title.setParts({ tuErp: getBrandName() });
        }
    },
};

registry.category("services").add("tu_erp_branding", tuErpBrandingService);
