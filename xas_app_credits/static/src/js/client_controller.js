/** @odoo-module **/
import { onMounted, onWillUnmount, useExternalListener } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { FormController } from "@web/views/form/form_controller";
import { formView } from "@web/views/form/form_view";
export class CreditClientController extends FormController {
    setup() {
        super.setup();
        this.creditOrm = useService("orm");
        this.creditStopped = false;
        this.creditSyncing = false;
        // Poll this dialog only. No opener access or cross-origin commands.
        onMounted(() => { this.creditTimer = setInterval(() => this.syncCredits(), 5000); });
        onWillUnmount(() => { this.creditStopped = true; clearInterval(this.creditTimer); });
        useExternalListener(window, "focus", () => this.syncCredits());
        useExternalListener(document, "visibilitychange", () => {
            if (!document.hidden) this.syncCredits();
        });
    }
    async syncCredits() {
        const record = this.model.root;
        if (this.creditStopped || this.creditSyncing || !record.resId) return;
        this.creditSyncing = true;
        try {
            // Preserve unsaved package choices and native editing behavior.
            if (await record.isDirty()) return;
            const result = await this.creditOrm.call("xas.app.credit.client", "action_sync", [[record.resId]]);
            if (result.changed && !this.creditStopped && !(await record.isDirty())) await record.load();
        } catch {
            // A temporary connection failure is retried on the next tick/focus.
        } finally { this.creditSyncing = false; }
    }
}
registry.category("views").add("xas_credit_client", { ...formView, Controller: CreditClientController });
