/** @odoo-module **/
import { registry } from "@web/core/registry";
import { browser } from "@web/core/browser/browser";

registry.category("services").add("xas_access_watch", {
    dependencies: ["rpc"],
    /** Vigila el acceso de la sesión abierta y la envía a activación si se revoca. */
    start(xas_env, { rpc: xas_rpc }) {
        let xas_pending = false;
        let xas_leaving = false;
        // Consulta el estado sin iniciar otra comprobación si ya hay una en curso.
        const xas_check = async () => {
            if (xas_pending || xas_leaving) {
                return;
            }
            xas_pending = true;
            try {
                const xas_result = await xas_rpc("/xas-shield/status", {}, { silent: true });
                if (xas_result.xas_authorized === false) {
                    xas_leaving = true;
                    browser.location.replace("/xas-shield/activation");
                }
            } catch {
                // Si falla la conexión, Odoo sigue comprobando en cada acción
                // si el permiso firmado sin conexión continúa vigente.
            } finally {
                xas_pending = false;
            }
        };
        // Comprueba periódicamente y también al recuperar conexión o volver a la pestaña.
        browser.setInterval(xas_check, 10000);
        browser.addEventListener("focus", xas_check);
        browser.addEventListener("online", xas_check);
        document.addEventListener("visibilitychange", () => {
            if (document.visibilityState === "visible") {
                xas_check();
            }
        });
        xas_check();
        return {};
    },
});
