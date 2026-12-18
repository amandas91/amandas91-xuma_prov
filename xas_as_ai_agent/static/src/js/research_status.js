/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { Component, onWillUnmount, xml } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

// Texto de sólo lectura: no utiliza el formato de una sola línea de CharField.
class WrappedFaqMessage extends Component {
    static props = { ...standardFieldProps };
    static template = xml`<div class="xas_faq_message_text" role="status" aria-live="polite" t-esc="props.record.data[props.name] || ''"/>`;
}
registry.category("fields").add("xas_wrapped_faq_message", {
    component: WrappedFaqMessage,
    supportedTypes: ["char"],
});

class ResearchStatus extends Component {
    static props = { ...standardFieldProps };
    static template = xml`
        <div t-att-class="'xas_ai_research_status xas_ai_research_status--' + value" role="status" aria-live="polite">
            <i t-att-class="value === 'queued' ? 'fa fa-spinner fa-spin' : (value === 'done' ? 'fa fa-check-circle' : 'fa fa-exclamation-circle')" aria-hidden="true"/>
            <div><strong t-esc="label"/><small t-if="value === 'queued'">Se completarán la solución y las palabras clave.</small><small t-if="value === 'done'">La propuesta sigue sujeta a aprobación humana.</small><small t-if="value === 'failed'">Puedes reintentar desde el botón de propuesta.</small></div>
        </div>`;

    setup() {
        this.orm = useService("orm");
        this.timer = browser.setInterval(() => this.refresh(), 5000);
        onWillUnmount(() => {
            this.destroyed = true;
            browser.clearInterval(this.timer);
        });
    }
    get value() { return this.props.record.data[this.props.name]; }
    get label() {
        return { queued: "IA: propuesta en preparación", done: "Propuesta lista para revisión", failed: "La IA no pudo completar la propuesta" }[this.value] || "Sin investigación";
    }
    async refresh() {
        const record = this.props.record;
        if (this.destroyed || this.refreshing || this.value !== "queued" || !record.resId) { return; }
        this.refreshing = true;
        try {
            const [result] = await this.orm.read("xas.ai.source", [record.resId], ["xas_research_state"]);
            if (!this.destroyed && this.props.record === record && result && result.id === record.resId && result.xas_research_state !== "queued" && !(await record.isDirty()) && !record.dirty) {
                await record.load();
            }
        } catch {
            // Reintenta al siguiente intervalo sin sobrescribir cambios del usuario.
        } finally { this.refreshing = false; }
    }
}
registry.category("fields").add("xas_ai_research_status", { component: ResearchStatus, supportedTypes: ["selection"] });
