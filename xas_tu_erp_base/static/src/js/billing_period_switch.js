/** @odoo-module **/
import { Component, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

class BillingPeriodSwitch extends Component {
    static props = { ...standardFieldProps };
    static template = xml`
        <div class="xas_odoo_pricing_switch">
            <span>Anual</span>
            <input type="checkbox" role="switch" aria-label="Periodo mensual (desactivado: anual)"
                t-att-checked="props.record.data[props.name] === 'monthly'"
                t-att-disabled="props.readonly" t-on-change="onChange"/>
            <span>Mensual</span>
        </div>`;

    onChange(ev) {
        return this.props.record.update({
            [this.props.name]: ev.target.checked ? "monthly" : "yearly",
        });
    }
}

registry.category("fields").add("xas_billing_period_switch", {
    component: BillingPeriodSwitch,
    supportedTypes: ["selection"],
});
