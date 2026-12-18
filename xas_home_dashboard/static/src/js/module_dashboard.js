/** @odoo-module **/

import { Component, onMounted } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";

// Coder: Giovany Villarreal (giv@analytica.space)
registry.category("services").add("tuerp_home_navigation", {
    dependencies: ["action", "menu"],
    start(env, {action, menu}) {
        return {goHome: async () => {
            const home = menu.getApps().find(app => app.xmlid === "xas_home_dashboard.menu_home_dashboard_root");
            if (home) { menu.setCurrentMenu(home.id); }
            return action.doAction("xas_home_dashboard.action_home_dashboard", {clearBreadcrumbs: true});
        }};
    },
});

const MODULES = {
    tuerp_sales_dashboard: {
        title: "Ventas",
        description: "Clientes, cotizaciones y pedidos en un solo lugar.",
        entries: [
            { title: "Registrar cliente", description: "Agrega los datos de un cliente.", icon: "fa-user-plus", model: "res.partner" },
            { title: "Crear cotización", description: "Prepara una propuesta comercial.", icon: "fa-file-text-o", model: "sale.order" },
            { title: "Consultar ventas", description: "Revisa pedidos confirmados.", icon: "fa-line-chart", action: "sale.action_orders" },
        ],
    },
    tuerp_purchase_dashboard: {
        title: "Compras",
        description: "Solicitudes, proveedores y órdenes de compra.",
        entries: [
            { title: "Solicitar compra", description: "Prepara una solicitud de presupuesto.", icon: "fa-shopping-bag", model: "purchase.order" },
            { title: "Órdenes vigentes", description: "Consulta el seguimiento de compras.", icon: "fa-list-alt", action: "purchase.purchase_form_action" },
            { title: "Registrar proveedor", description: "Agrega un proveedor al directorio.", icon: "fa-truck", model: "res.partner", context: { res_partner_search_mode: "supplier" } },
            { title: "Productos", description: "Consulta el catálogo de productos.", icon: "fa-cubes", action: "product.product_template_action" },
            { title: "Ajustes", description: "Configura las opciones de compras.", icon: "fa-cog", action: "base.action_res_config_settings" },
        ],
    },
    tuerp_pos_dashboard: {
        title: "Punto de venta",
        description: "Accede a tus cajas, tickets y productos.",
        entries: [
            { title: "Puntos de venta", description: "Abre o administra tus puntos de venta.", icon: "fa-desktop", action: "point_of_sale.action_pos_config_kanban" },
            { title: "Órdenes", description: "Consulta los tickets registrados.", icon: "fa-list-alt", action: "point_of_sale.action_pos_pos_form" },
            { title: "Productos", description: "Consulta el catálogo para POS.", icon: "fa-cubes", action: "point_of_sale.product_template_action_pos_product" },
            { title: "Ajustes", description: "Configura el punto de venta.", icon: "fa-cog", action: "point_of_sale.action_pos_configuration" },
        ],
    },
    tuerp_inventory_dashboard: {
        title: "Inventario",
        description: "Controla operaciones, existencias y productos.",
        entries: [
            { title: "Operaciones", description: "Revisa transferencias y movimientos.", icon: "fa-exchange", action: "stock.action_picking_tree_all" },
            { title: "Resumen de inventario", description: "Consulta las operaciones por almacén.", icon: "fa-bar-chart", action: "stock.stock_picking_action_picking_type" },
            { title: "Crear producto", description: "Agrega un producto al catálogo.", icon: "fa-plus-square", model: "product.template" },
            { title: "Productos", description: "Consulta el catálogo existente.", icon: "fa-cubes", action: "stock.product_template_action_product" },
        ],
    },
};

class TuErpModuleDashboard extends Component {
    static template = "home_dashboard.ModuleDashboard";
    static props = { action: Object, "*": true };

    setup() {
        this.actionService = useService("action");
        this.homeNavigation = useService("tuerp_home_navigation");
        this.module = MODULES[this.props.action.tag];
        onMounted(() => {
            if (session.tuerp_native_support) {
                const nativeActions = {
                    tuerp_sales_dashboard: "sale.action_orders",
                    tuerp_purchase_dashboard: "purchase.purchase_form_action",
                    tuerp_pos_dashboard: "point_of_sale.action_pos_config_kanban",
                    tuerp_inventory_dashboard: "stock.stock_picking_action_picking_type",
                };
                return this.actionService.doAction(nativeActions[this.props.action.tag]);
            }
        });
    }

    openEntry(entry) {
        if (entry.action) {
            return this.actionService.doAction(entry.action);
        }
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: entry.model,
            views: [[false, "form"]],
            target: "current",
            context: entry.context || {},
        });
    }
}

for (const tag of Object.keys(MODULES)) {
    registry.category("actions").add(tag, TuErpModuleDashboard);
}
