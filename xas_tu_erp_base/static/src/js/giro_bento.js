/** @odoo-module **/

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

// Icono y texto de cada tarjeta. Un giro sin entrada usa DEFAULT_DETAILS.
const GIRO_DETAILS = {
    abarrotes: { icon: "fa-shopping-basket", description: "Lácteos, bebidas, botanas, abarrotes y limpieza." },
    miscelanea: { icon: "fa-shopping-bag", description: "Surtido variado con precios, costos y proveedor." },
    ferreteria: { icon: "fa-wrench", description: "Herramientas, material eléctrico y plomería." },
    papeleria_merceria: { icon: "fa-scissors", description: "Útiles escolares, oficina, hilos y botones." },
    refaccionaria: { icon: "fa-car", description: "Refacciones, aceites y accesorios." },
    ropa: { icon: "fa-tags", description: "Prendas y accesorios de vestir." },
};
const DEFAULT_DETAILS = { icon: "fa-cubes", description: "" };

export class GiroBento extends Component {
    static template = "xas_tu_erp_base.GiroBento";
    static props = { ...standardFieldProps };

    get cards() {
        const selected = this.props.record.data[this.props.name];
        return this.props.record.fields[this.props.name].selection.map(([value, label]) => ({
            ...(GIRO_DETAILS[value] || DEFAULT_DETAILS),
            value,
            label,
            active: value === selected,
        }));
    }

    select(value) {
        // Volver a elegir el mismo giro no debe reiniciar los productos desmarcados.
        if (!this.props.readonly && value !== this.props.record.data[this.props.name]) {
            this.props.record.update({ [this.props.name]: value });
        }
    }
}

registry.category("fields").add("giro_bento", {
    component: GiroBento,
    supportedTypes: ["selection"],
});
