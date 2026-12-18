/** @odoo-module **/
import { Component, onMounted, onWillUnmount, useState, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { rpcBus } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { useBus, useService } from "@web/core/utils/hooks";
import { FormController } from "@web/views/form/form_controller";

export function isStampRequest(data) {
    const p = data?.params;
    return (p?.model === "xas.app.credit.confirm" && p.method === "action_confirm") ||
        (["account.move", "account.payment"].includes(p?.model) && ["action_generate_cfdi", "action_sw_demo_stamp"].includes(p.method));
}

registry.category("services").add("xas_cfdi_progress", {
    start(env) {
        const state = { active: false, message: "Estamos procesando el timbrado. Espere la respuesta del servicio." };
        const listeners = new Set();
        const pending = new Set();
        function notify() { for (const listener of listeners) listener({ ...state }); }
        rpcBus.addEventListener("RPC:REQUEST", ({ detail }) => {
            if (!isStampRequest(detail.data)) return;
            pending.add(detail.data.id);
            state.active = true;
            state.message = "Estamos procesando el timbrado. Espere la respuesta del servicio.";
            notify();
        });
        rpcBus.addEventListener("RPC:RESPONSE", ({ detail }) => {
            if (!pending.delete(detail.data.id)) return;
            state.active = pending.size > 0;
            notify();
            env.bus.trigger("XAS_CFDI_RESPONSE");
        });
        return {
            state,
            subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); },
            update(message) { if (state.active && message) { state.message = message; notify(); } },
        };
    },
});

class StampProgress extends Component {
    static template = xml`<div t-if="state.active" class="xas_cfdi_processing" aria-busy="true">
        <div class="xas_cfdi_processing_card" role="status" aria-live="polite">
            <progress class="xas_cfdi_spinner" aria-label="Timbrado en proceso"/>
            <h2>Procesando CFDI</h2><p t-esc="state.message"/>
            <small>La factura se actualizará automáticamente al recibir el resultado.</small>
        </div></div>`;
    static props = {};
    setup() {
        const progress = useService("xas_cfdi_progress");
        this.state = useState({ ...progress.state });
        const unsubscribe = progress.subscribe((state) => Object.assign(this.state, state));
        onWillUnmount(unsubscribe);
    }
}
registry.category("main_components").add("XasCfdiProgress", { Component: StampProgress });

patch(FormController.prototype, {
    setup() {
        super.setup(...arguments);
        this.xasStampOrm = useService("orm");
        this.xasStampProgress = useService("xas_cfdi_progress");
        this.xasStampStopped = false;
        onMounted(() => { this.xasStampTimer = setInterval(() => this.xasSyncStamp(), 2500); });
        onWillUnmount(() => { this.xasStampStopped = true; clearInterval(this.xasStampTimer); });
        useBus(this.env.bus, "XAS_CFDI_RESPONSE", () => this.xasSyncStamp(true));
    },
    async xasSyncStamp(force = false) {
        const record = this.model.root;
        if (this.xasStampStopped || this.xasStampSyncing || record.resModel !== "account.move" || !record.resId || !record.fields.xas_sw_demo_mode) return;
        const recordId = record.resId;
        this.xasStampSyncing = true;
        try {
            // A refresh must never discard edits or start another stamping request.
            if (await record.isDirty()) return;
            const value = await this.xasStampOrm.call("account.move", "xas_get_cfdi_progress", [[record.resId]]);
            if (this.xasStampStopped || this.model.root !== record || record.resId !== recordId) return;
            this.xasStampProgress.update(value.message);
            const changed = this.xasStampRevision === undefined ? Boolean(value.revision) : this.xasStampRevision !== value.revision;
            this.xasStampRevision = value.revision;
            if ((changed || force) && !(await record.isDirty())) await record.load();
        } catch {
            // A failed read is retried; the original RPC still owns error reporting.
        } finally { this.xasStampSyncing = false; }
    },
});
