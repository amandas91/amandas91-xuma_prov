/** @odoo-module **/

import { markup, onMounted, useState } from "@odoo/owl";
import { UserMenu } from "@web/webclient/user_menu/user_menu";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { session } from "@web/session";
const userMenuRegistry = registry.category("user_menuitems");

const TU_ERP_LOGOUT_ROUTE = "/tu-erp/logout";

function tuErpLogOutItem() {
    return {
        type: "item",
        id: "tu_erp_logout",
        description: markup`
            <span class="d-flex align-items-center gap-2">
                <i class="fa fa-sign-out" role="img" aria-label="${_t("Cerrar sesión")}"></i>
                <span>${_t("Cerrar sesión")}</span>
            </span>`,
        href: `${browser.location.origin}${TU_ERP_LOGOUT_ROUTE}`,
        callback: () => {
            browser.navigator.serviceWorker?.controller?.postMessage("user_logout");
            browser.location.replace(TU_ERP_LOGOUT_ROUTE);
        },
        sequence: 70,
    };
}

function tuErpSupportItem(env) {
    return {
        type: "item",
        id: "tu_erp_support_request",
        description: markup`
            <span class="d-flex align-items-center gap-2">
                <i class="fa fa-life-ring" role="img" aria-label="${_t("Solicitar soporte")}"></i>
        <span>${_t("Solicitar soporte")}</span>
            </span>`,
        callback: async () => {
            // Se solicita primero el diccionario completo de la acción para
            // evitar que el cliente intente procesar una acción indefinida.
            const action = await env.services.orm.call(
                "xas.tuerp.support.request.wizard",
                "action_open",
                []
            );
            await env.services.action.doAction(action);
        },
        // Debe mostrarse inmediatamente después de Cerrar sesión.
        sequence: 71,
    };
}

function tuErpUpdatePlanItem(env) {
    return {
        type: "item",
        id: "tu_erp_update_plan",
        description: markup`
            <span class="d-flex align-items-center gap-2">
                <i class="fa fa-credit-card" role="img" aria-label="${_t("Actualizar plan")}"></i>
                <span>${_t("Actualizar plan")}</span>
            </span>`,
        callback: async () => {
            const action = await env.services.orm.call(
                "xas.tuerp.plan.update.wizard",
                "action_open",
                []
            );
            await env.services.action.doAction(action);
        },
        // Se muestra después de la opción de soporte dentro del menú del usuario.
        sequence: 72,
    };
}

function tuErpRedeemCodeItem(env) {
    return {
        type: "item",
        id: "tu_erp_redeem_code",
        description: markup`
            <span class="d-flex align-items-center gap-2">
                <i class="fa fa-ticket" aria-hidden="true"></i>
                <span>${_t("Canjea un código")}</span>
            </span>`,
        show: () => user.isSystem && session.db !== "ADMIN_TU_ERP",
        callback: async () => {
            const action = await env.services.orm.call(
                "res.users", "action_open_premium_access", [[user.userId]]
            );
            await env.services.action.doAction(action);
        },
        sequence: 73,
    };
}

patch(UserMenu.prototype, {
    setup() {
        super.setup();
        this.tuErpPlan = useState({ name: "", color: "#6C757D" });
        onMounted(async () => {
            if (session.db === "ADMIN_TU_ERP") {
                this.tuErpPlan.name = _t("Administración");
                this.tuErpPlan.color = "#76506F";
                return;
            }
            try {
                const result = await this.env.services.orm.call(
                    "xas.user.connection", "get_current_plan", []
                );
                this.tuErpPlan.name = result?.name || _t("Sin plan");
                this.tuErpPlan.color = result?.color || "#6C757D";
                if (result?.renewal_required) {
                    const renewalKey = `tu_erp_renewal_prompt_${session.db}`;
                    if (!browser.sessionStorage.getItem(renewalKey)) {
                        browser.sessionStorage.setItem(renewalKey, "shown");
                        const action = await this.env.services.orm.call(
                            "xas.tuerp.plan.update.wizard", "action_open", []
                        );
                        await this.env.services.action.doAction(action);
                    }
                }
            } catch (error) {
                // La consulta del plan es informativa y nunca debe impedir
                // que el cliente web termine de iniciar.
                console.warn("No fue posible consultar el plan de TU ERP.", error);
                this.tuErpPlan.name = _t("Sin plan");
                this.tuErpPlan.color = "#6C757D";
            }
        });
        // Se elimina por completo la opción original de Odoo y se registra una
        // opción propia con una clave y un endpoint exclusivos de TU ERP.
        userMenuRegistry.remove("log_out");
        userMenuRegistry.add("tu_erp_log_out", tuErpLogOutItem, { force: true });
        userMenuRegistry.add("tu_erp_support_request", tuErpSupportItem, { force: true });
        userMenuRegistry.add("tu_erp_update_plan", tuErpUpdatePlanItem, { force: true });
        userMenuRegistry.add("tu_erp_redeem_code", tuErpRedeemCodeItem, { force: true });
        for (const key of [
            "support",
            "shortcuts",
            "separator",
            "odoo_account",
            "install_pwa",
        ]) {
            userMenuRegistry.remove(key);
        }
    }
});
