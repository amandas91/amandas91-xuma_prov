/** @odoo-module **/

import { Component, onWillUnmount, onWillUpdateProps, useState, xml } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

function toMilliseconds(value) {
    if (!value) {
        return null;
    }
    return typeof value.toMillis === "function" ? value.toMillis() : Date.parse(value);
}

class SupportCountdown extends Component {
    static props = { ...standardFieldProps };
    static template = xml`
        <div t-att-class="'xas_support_countdown xas_support_countdown--' + tone"
             role="status" aria-live="off">
            <svg t-if="tone === 'expired'" class="xas_support_countdown__icon xas_support_countdown__skull" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M8 20v-3l-3-2V9a7 7 0 0 1 14 0v6l-3 2v3H8Z"/>
                <circle cx="8.5" cy="10.5" r="1.5" fill="currentColor" stroke="none"/>
                <circle cx="15.5" cy="10.5" r="1.5" fill="currentColor" stroke="none"/>
                <path d="m12 13-1 2h2l-1-2Z" fill="currentColor" stroke="none"/>
                <path d="M10 17v3m4-3v3"/>
            </svg>
            <span t-else="" t-att-class="'xas_support_countdown__icon fa ' + iconClass" aria-hidden="true"/>
            <div class="xas_support_countdown__content">
                <span class="xas_support_countdown__label" t-esc="label"/>
                <strong class="xas_support_countdown__time" t-esc="displayTime"/>
            </div>
        </div>`;

    setup() {
        this.state = useState({ now: browser.performance.now() });
        this.capture(this.props);
        this.interval = browser.setInterval(() => {
            this.state.now = browser.performance.now();
        }, 1000);
        this.pollInterval = browser.setInterval(() => this.refreshPendingTicket(), 5000);
        onWillUpdateProps((nextProps) => {
            const nextKey = this.snapshotKey(nextProps);
            if (nextKey !== this.key) {
                this.capture(nextProps);
            }
        });
        onWillUnmount(() => {
            browser.clearInterval(this.interval);
            browser.clearInterval(this.pollInterval);
        });
    }

    async refreshPendingTicket() {
        const record = this.props.record;
        if (this.polling || !record.resId || record.data.xas_state !== "authorized") {
            return;
        }
        this.polling = true;
        try {
            // No se deben reemplazar notas u otros cambios sin guardar en el formulario.
            if (!(await record.isDirty())) {
                await record.load();
            }
        } catch {
            // Un fallo temporal de red no debe interrumpir el contador.
        } finally {
            this.polling = false;
        }
    }

    snapshotKey(props) {
        const data = props.record.data;
        return [
            props.record.resId,
            data.xas_state,
            toMilliseconds(data[props.name]),
            toMilliseconds(data.xas_countdown_server_now),
            toMilliseconds(data.xas_connected_at),
            data.xas_access_duration_minutes,
        ].join(":");
    }

    capture(props) {
        const data = props.record.data;
        const deadline = toMilliseconds(data[props.name]);
        const serverNow = toMilliseconds(data.xas_countdown_server_now);
        // Coder: Giovany Villarreal (giv@analytica.space)
        // El periodo real usa la primera conexión y el vencimiento efectivo del servidor.
        const connectedAt = toMilliseconds(data.xas_connected_at);
        this.totalDurationMs = deadline !== null && connectedAt !== null
            ? Math.max(0, deadline - connectedAt)
            : Math.max(0, Number(data.xas_access_duration_minutes) || 0) * 60000;
        this.key = this.snapshotKey(props);
        this.initialRemainingMs = deadline === null || serverNow === null
            ? 0 : Math.max(0, deadline - serverNow);
        this.startedAt = browser.performance.now();
        this.state.now = this.startedAt;
    }

    get remainingMs() {
        // La referencia es el servidor; performance.now evita cambios del reloj local.
        return Math.max(0, this.initialRemainingMs - (this.state.now - this.startedAt));
    }

    get remainingSeconds() {
        return Math.ceil(this.remainingMs / 1000);
    }

    get remainingPercentage() {
        return this.totalDurationMs > 0 ? Math.min(100, this.remainingMs / this.totalDurationMs * 100) : 0;
    }

    get isActive() {
        return this.props.record.data.xas_state === "in_progress";
    }

    get tone() {
        const state = this.props.record.data.xas_state;
        if (state === "expired" || (this.isActive && this.remainingMs === 0)) {
            return "expired";
        }
        if (state === "done" || state === "cancelled") {
            return "closed";
        }
        if (!this.isActive) {
            return "waiting";
        }
        if (this.remainingPercentage <= 10) {
            return "danger";
        }
        return this.remainingPercentage <= 60 ? "warning" : "active";
    }

    get iconClass() {
        const state = this.props.record.data.xas_state;
        return state === "done" ? "fa-check-circle" : state === "cancelled" ? "fa-ban" : "fa-clock-o";
    }

    get label() {
        const state = this.props.record.data.xas_state;
        if (state === "done") {
            return "Soporte finalizado";
        }
        if (state === "cancelled") {
            return "Soporte cancelado";
        }
        if (state === "open") {
            return "Pendiente de atención";
        }
        if (state === "waiting_access") {
            return "Esperando autorización del cliente";
        }
        if (state === "authorized") {
            return "Esperando la primera conexión a la base cliente";
        }
        if (!this.isActive || this.remainingSeconds === 0) {
            return "Acceso de soporte vencido";
        }
        return "Tiempo restante de acceso";
    }

    get displayTime() {
        if (this.props.record.data.xas_state === "expired") { return "00:00:00"; }
        if (!this.isActive) {
            return "—";
        }
        const seconds = this.remainingSeconds;
        const hours = Math.floor(seconds / 3600);
        const minutes = Math.floor((seconds % 3600) / 60);
        const remainder = seconds % 60;
        return [hours, minutes, remainder]
            .map((part) => String(part).padStart(2, "0"))
            .join(":");
    }
}

registry.category("fields").add("xas_support_countdown", {
    component: SupportCountdown,
    supportedTypes: ["datetime"],
});
