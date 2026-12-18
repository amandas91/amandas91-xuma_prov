/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { Breadcrumbs } from "@web/search/breadcrumbs/breadcrumbs";
import { useService } from "@web/core/utils/hooks";

const HOME_CRUMB_NAMES = new Set([
    "home dashboard",
    "home",
    "inicio",
]);

patch(Breadcrumbs, {
    template: "xas_tu_erp_base.Breadcrumbs",
});

patch(Breadcrumbs.prototype, {
    setup() {
        super.setup();
        this.actionService = useService("action");
    },

    /**
     * Omite el crumb del Home Dashboard: ya lo cubre el botón "Inicio".
     */
    get displayBreadcrumbs() {
        return (this.props.breadcrumbs || []).filter((crumb) => {
            const name = String(crumb?.name || "").trim().toLowerCase();
            return name && !HOME_CRUMB_NAMES.has(name);
        });
    },

    async goToInicio() {
        try {
            await this.actionService.doAction("xas_home_dashboard.action_home_dashboard", {
                clearBreadcrumbs: true,
            });
            return;
        } catch {
            // Home Dashboard puede no estar instalado
        }
        try {
            await this.actionService.restore();
        } catch {
            // Sin historial de acciones
        }
    },
});
