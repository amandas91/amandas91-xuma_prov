/** @odoo-module **/

import { Component } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { getBrandName } from "@xas_tu_erp_base/js/branding";

/**
 * Header de página (marca + título + subtítulo).
 */
export class TuErpPageHeader extends Component {
    static template = "xas_tu_erp_base.PageHeader";
    static props = {
        title: String,
        subtitle: { type: String, optional: true },
        currentLabel: { type: String, optional: true },
        showBreadcrumb: { type: Boolean, optional: true },
        onBack: { type: Function, optional: true },
        slots: { type: Object, optional: true },
    };

    setup() {
        this.actionService = useService("action");
        this.brandName = getBrandName();
    }

    get showBreadcrumb() {
        return this.props.showBreadcrumb !== false;
    }

    get currentLabel() {
        return this.props.currentLabel || this.props.title;
    }

    async goToInicio() {
        if (this.props.onBack) {
            await this.props.onBack();
            return;
        }
        try {
            await this.actionService.doAction("xas_home_dashboard.action_home_dashboard", {
                clearBreadcrumbs: true,
            });
        } catch {
            try {
                await this.actionService.restore();
            } catch {
                // Sin destino
            }
        }
    }
}
