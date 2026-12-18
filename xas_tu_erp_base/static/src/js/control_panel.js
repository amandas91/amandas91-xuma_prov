/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { getBrandName } from "@xas_tu_erp_base/js/branding";

patch(ControlPanel, {
    template: "xas_tu_erp_base.ControlPanel",
});

patch(ControlPanel.prototype, {
    get pageTitle() {
        const fromConfig = this.env.config.getDisplayName?.();
        if (fromConfig) {
            return fromConfig;
        }
        if (this.env.config.actionName) {
            return this.env.config.actionName;
        }
        const crumbs = this.breadcrumbs || [];
        const last = crumbs[crumbs.length - 1];
        return last?.name || getBrandName();
    },

    get pageSubtitle() {
        return "";
    },
});
