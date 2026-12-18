/** @odoo-module **/

import { Component } from "@odoo/owl";
import { session } from "@web/session";
import { useService } from "@web/core/utils/hooks";
import { getBrandName } from "@xas_tu_erp_base/js/branding";

/**
 * Banner de versión gratuita (backend y POS).
 * Sin dependencia de WebClient — el registro en WebClient va en license_banner_web.js.
 */
export class LicenseBanner extends Component {
    static template = "xas_tu_erp_base.LicenseBanner";
    static props = {};

    setup() {
        this.action = useService("action");
        this.orm = useService("orm");
        this.showBanner = !session.tuerp_is_licensed;
        this.brandName = getBrandName();

        if (this.showBanner) {
            document.body.classList.add("o_tuerp_free");
            document.body.classList.remove("o_tuerp_licensed");
        } else {
            document.body.classList.add("o_tuerp_licensed");
            document.body.classList.remove("o_tuerp_free");
        }
    }

    async onActivateLicense() {
        try {
            const action = await this.orm.call(
                "xas.tuerp.plan.update.wizard",
                "action_open",
                []
            );
            await this.action.doAction(action);
        } catch (error) {
            console.warn("No se pudo abrir la activación de licencia:", error);
        }
    }
}
