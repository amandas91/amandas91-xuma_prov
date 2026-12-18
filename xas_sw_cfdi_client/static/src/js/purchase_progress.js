/** @odoo-module **/
import { Component, onWillStart, onWillUpdateProps, reactive, useState, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

// Survives closing the wizard: payment takes place in a separate tab.
registry.category("services").add("xas_sw_purchase_progress", {
    dependencies: ["orm", "notification", "action"],
    start(env, { orm, notification, action }) {
        const entries = reactive({});
        const busy = new Set();
        async function refresh(id) {
            if (busy.has(id)) return;
            busy.add(id);
            try {
                const value = await orm.call("xas.sw.purchase.wizard", "purchase_progress", [id]);
                const previous = entries[id];
                if (previous?.loaded && previous.environment === value.environment && value.balance > previous.balance) {
                    notification.add(`Ya tienes ${value.balance} timbres disponibles. Tu saldo se actualizó automáticamente.`, {
                        title: "Saldo de timbres actualizado", type: "success",
                    });
                }
                entries[id] = { ...value, loaded: true, error: false, checked: new Date().toLocaleTimeString() };
            } catch {
                entries[id] = { ...entries[id], error: true };
            } finally {
                busy.delete(id);
            }
        }
        setInterval(() => {
            for (const id of Object.keys(entries)) void refresh(Number(id));
        }, 60000);
        window.addEventListener("message", (event) => {
            if (event.origin !== "https://tuerp.analyticaspace.online" || event.data?.type !== "xas-sw-payment-credited") return;
            for (const id of Object.keys(entries)) void refresh(Number(id));
            if (event.data.open === true) void action.doAction("xas_sw_cfdi_client.action_purchase");
        });
        return { entries, watch(id) { if (!entries[id]) entries[id] = { loaded: false }; return refresh(id); } };
    },
});

class LiveBalance extends Component {
    static props = { ...standardFieldProps };
    static template = xml`
        <div class="w-100">
            <div class="xas_sw_notice" role="status" aria-live="polite">
                <i class="fa fa-refresh"/>
                <span t-if="status.error">No pudimos actualizar el saldo. Conservamos la última lectura y volveremos a intentarlo automáticamente.</span>
                <span t-elif="!status.loaded">Consultando tu saldo…</span>
                <span t-elif="status.delivery_pending">Estamos verificando y habilitando <t t-esc="status.delivery_pending"/> timbres de tu compra. No necesitas pagar otra vez.</span>
                <span t-elif="status.payment_pending">Estamos esperando la confirmación del pago y la acreditación de tus timbres. Un pago pendiente no confirma una compra.</span>
                <span t-else="">Saldo actualizado. Si acabas de comprar, verificaremos la acreditación automáticamente.</span>
                <small class="d-block mt-1">Puedes cerrar esta ventana y seguir trabajando. Consultamos cada minuto mientras TU ERP siga abierto; te avisaremos cuando cambie el saldo. El proceso puede tardar más según la confirmación del pago.</small>
                <small t-if="status.checked" class="d-block mt-1">Última consulta: <t t-esc="status.checked"/></small>
            </div>
            <div t-if="status.loaded" class="xas_sw_stats">
                <div class="xas_sw_stat xas_sw_stat_primary"><span>Disponibles</span><strong t-esc="status.balance"/><small>Listos para timbrar</small></div>
                <div class="xas_sw_stat"><span>En proceso</span><strong t-esc="status.reserved"/><small>Reservados hasta confirmar el timbrado</small></div>
                <div class="xas_sw_stat"><span>Consumidos</span><strong t-esc="status.consumed"/><small>CFDI timbrados correctamente</small></div>
            </div>
        </div>`;
    setup() {
        this.progress = useService("xas_sw_purchase_progress");
        this.entries = useState(this.progress.entries);
        onWillStart(() => this.watch(this.props));
        onWillUpdateProps((props) => this.watch(props));
    }
    company(props = this.props) { return props.record.data.xas_company_id?.id; }
    watch(props) {
        const id = this.company(props);
        if (id) return this.progress.watch(id);
    }
    get status() { return this.entries[this.company()] || {}; }
}
registry.category("fields").add("xas_sw_live_balance", { component: LiveBalance, supportedTypes: ["integer"] });
