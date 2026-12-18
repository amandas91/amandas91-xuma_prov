/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { Component, onWillStart, onWillUnmount, onWillUpdateProps, onPatched, useRef, useState, xml } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

class SupportConversation extends Component {
    static props = { ...standardFieldProps };
    static template = xml`
        <div>
            <div t-ref="messages" class="xas_message_thread" role="log" aria-live="polite" aria-label="Conversación con el cliente">

                <div t-foreach="state.messages" t-as="message" t-key="message.id" t-att-class="'xas_message_bubble ' + (message.from_customer ? 'xas_message_customer' : 'xas_message_technician')">
                    <strong><t t-esc="message.from_customer ? 'Cliente' : 'Técnico'"/> · <t t-esc="message.author"/></strong>
                    <div t-esc="message.body"/><time t-esc="formatDate(message.date)"/>
                </div>
            </div>
            <small t-if="state.error" class="text-danger" role="status">No se pudo actualizar la conversación. Reintentando…</small>
            <small class="text-muted">Envía tu respuesta desde «Enviar mensaje» en el chatter.</small>
        </div>`;

    setup() {
        this.orm = useService("orm");
        this.bus = useService("bus_service");
        this.state = useState({ messages: [], error: false });
        this.messagesRef = useRef("messages");
        this.ticketId = this.props.record.resId;
        this.onUpdate = ({id}) => { if (id === this.ticketId) { this.refresh(); } };
        this.bus.subscribe("xas_support_updated", this.onUpdate);
        onWillStart(() => this.refresh());
        this.timer = browser.setInterval(() => this.refresh(), 5000);
        onWillUpdateProps((props) => {
            if (this.ticketId !== props.record.resId) {
                this.ticketId = props.record.resId;
                this.state.messages = [];
                this.refresh();
            }
        });
        onPatched(() => {
            const key = `${this.ticketId}:${this.state.messages.at(-1)?.id}`;
            if (this.messagesRef.el && key !== this.lastKey) {
                this.messagesRef.el.scrollTop = this.messagesRef.el.scrollHeight;
                this.lastKey = key;
            }
        });
        onWillUnmount(() => {
            this.destroyed = true;
            browser.clearInterval(this.timer);
            this.bus.unsubscribe("xas_support_updated", this.onUpdate);
        });
    }

    async refresh() {
        const id = this.ticketId;
        if (!id) { return; }
        const revision = this.revision = (this.revision || 0) + 1;
        try {
            const ticket = await this.orm.call("xas.tuerp.support.request", "get_conversation", [[id]]);
            if (!this.destroyed && revision === this.revision && id === this.ticketId) {
                this.state.messages = ticket.messages;
                this.state.error = false;
            }
        } catch {
            if (!this.destroyed && revision === this.revision) { this.state.error = true; }
        }
    }

    formatDate(value) {
        return value ? luxon.DateTime.fromSQL(value, {zone: "utc"}).toLocal().toFormat("dd/MM HH:mm") : "";
    }
}
registry.category("fields").add("xas_support_conversation", { component: SupportConversation, supportedTypes: ["text"] });
