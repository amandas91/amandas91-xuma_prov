/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { ActionHelper } from "@web/views/action_helper";

patch(ActionHelper, {
    template: "xas_tu_erp_base.EmptyState",
});
