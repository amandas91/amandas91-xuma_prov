/** @odoo-module **/
import { Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
export class ResourceDashboard extends Component {
    static template = "xas_app_credits.ResourceDashboard";
    static props = standardWidgetProps;
    setup() {
        this.orm = useService("orm");
        this.state = useState({ cards: [], loading: true, error: false, progress: 0, environment: "" });
        this.stopped = false;
        onMounted(() => this.load());
        onWillUnmount(() => { this.stopped = true; cancelAnimationFrame(this.frame); });
    }
    async load() {
        if (this.fetching) return;
        this.fetching = true;
        this.state.loading = true;
        this.state.error = false;
        cancelAnimationFrame(this.frame);
        try {
            const data = await this.orm.call("res.users", "get_resource_dashboard", []);
            if (this.stopped) return;
            this.state.cards = data.cards;
            this.state.environment = data.environment;
            this.state.progress = 0;
            if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) this.state.progress = 1;
            else {
                const start = performance.now();
                const tick = (now) => {
                    if (this.stopped) return;
                    const fraction = Math.min(1, (now - start) / 1400);
                    this.state.progress = 1 - Math.pow(1 - fraction, 3);
                    if (fraction < 1) this.frame = requestAnimationFrame(tick);
                };
                this.frame = requestAnimationFrame(tick);
            }
        } catch {
            if (!this.stopped) this.state.error = true;
        } finally {
            this.fetching = false;
            if (!this.stopped) this.state.loading = false;
        }
    }
    number(value) { return new Intl.NumberFormat("es-MX").format(Math.round(value || 0)); }
    ratio(card) { return card.total ? Math.min(1, card.available / card.total) * this.state.progress : 0; }
    needle(card) { return `rotate(${-90 + 180 * this.ratio(card)} 120 120)`; }
    arc(card) { return `${this.ratio(card) * 100} 100`; }
    valueText(card) {
        return card.total ? `${this.number(card.available)} disponibles de ${this.number(card.total)} registrados` : "Sin saldo acreditado";
    }
}
registry.category("view_widgets").add("xas_resource_dashboard", { component: ResourceDashboard });
