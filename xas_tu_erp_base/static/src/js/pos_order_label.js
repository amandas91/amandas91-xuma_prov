/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { OrderTabs } from "@point_of_sale/app/components/order_tabs/order_tabs";


console.log("CARGO POS_ORDER_LABEL");


patch(OrderTabs.prototype, {
    /**
     * Normalmente OrderTabs construye items con un label numérico.
     * Aquí interceptamos y lo enriquecemos.
     */
    get items() {
        const items = this._super?.() || this.props.items || [];

        return items.map((order) => {
            if (order.get_partner && order.get_partner()) {
                return {
                    ...order,
                    name: `${order.get_partner().name} (${order.sequence_number})`,
                };
            }
            return order;
        });
    },
});