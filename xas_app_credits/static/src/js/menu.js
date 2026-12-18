/** @odoo-module **/
import { registry } from "@web/core/registry";
import { markup } from "@odoo/owl";
import { session } from "@web/session";
import { user } from "@web/core/user";
import { _t } from "@web/core/l10n/translation";
registry.category("user_menuitems").add("xas_app_credits", (env) => ({
    type: "item", id: "xas_app_credits", description: markup`<span class="d-flex align-items-center gap-2"><i class="fa fa-diamond" aria-hidden="true"></i><span>${_t("Mis créditos")}</span></span>`, sequence: 74,
    show: () => user.isSystem && session.xas_credit_client_database === true,
    callback: async () => {
        const action = await env.services.orm.call("xas.app.credit.client", "action_open", []);
        await env.services.action.doAction(action);
    },
}));
