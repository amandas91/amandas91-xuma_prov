/** @odoo-module **/

import { Component, onWillUnmount, onPatched, useRef, useState, useExternalListener } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { getBrandName } from "@xas_tu_erp_base/js/branding";

export class TuErpSupportChatbot extends Component {
    static template = "xas_tu_erp_base.SupportChatbot";
    static props = {};

    setup() {
        this.orm = useService("orm");
        // Coder: Giovany Villarreal (giv@analytica.space)
        this.bus = useService("bus_service");
        this.messagesRef = useRef("messages");
        this.onSupportUpdate = () => { this.refreshNotifications(); this.refreshTickets(true); };
        this.bus.subscribe("xas_support_updated", this.onSupportUpdate);
        this.refreshTimer = browser.setInterval(() => { this.refreshNotifications(); this.refreshTickets(); }, 5000);
        this.typingClock = browser.setInterval(() => { this.state.clock = Date.now(); }, 1000);
        useExternalListener(document, 'visibilitychange', () => this.markVisibleRead());
        useExternalListener(window, 'focus', () => { this.refreshNotifications(); this.markVisibleRead(); });
        onWillUnmount(() => {
            this.destroyed = true;
            browser.clearInterval(this.refreshTimer);
            browser.clearInterval(this.typingClock);
            this.bus.unsubscribe("xas_support_updated", this.onSupportUpdate);
        });
        onPatched(() => {
            const element = this.messagesRef.el;
            const key = `${this.state.selectedTicket?.id}:${this.state.selectedTicket?.messages.at(-1)?.id}:${this.state.selectedTicket?.can_authorize}:${this.state.selectedTicket?.access_authorized}`;
            if (element && key !== this.lastMessageKey) {
                element.scrollTop = element.scrollHeight;
                this.lastMessageKey = key;
            }
            this.markVisibleRead();
        });
        this.notification = useService("notification");
        this.storageKey = `tu_erp_support_chat_seen_${session.db}`;
        this.brandName = getBrandName();
        this.state = useState({
            open: false,
            minimized: false,
            validatingTechnician: false,
            submitting: false,
            step: "subject",
            subject: "",
            description: "",
            technicianLogin: "",
            technicianName: "",
            technicianError: "",
            requesterName: "",
            attention: !browser.localStorage.getItem(this.storageKey),
            resultId: false,
            aiEnabled: false,
            aiBusy: false,
            aiAnswer: "",
            aiSources: [],
            aiTours: [],
            aiError: "",
            tickets: [],
            showArchived: false,
            archiveBusy: false,
            selectedTicket: null,
            message: "",
            accessConsent: false,
            notices: {},
            clock: Date.now(),
        });
        useBus(this.env.bus, 'XAS:SUPPORT-NOTICES-REQUEST', () => this.refreshNotifications());
        useBus(this.env.bus, 'XAS:SUPPORT-OPEN', async ({detail}) => {
            await this.openChat();
            await this.showTickets();
            const ticket = this.state.tickets.find(item => item.id === detail.id);
            if (ticket) { this.selectTicket(ticket); }
        });
        this.refreshNotifications();
    }

    async openChat() {
        this.state.open = true;
        this.state.minimized = false;
        this.refreshTickets();
        this.state.attention = false;
        browser.localStorage.setItem(this.storageKey, "1");
        if (!this.state.requesterName) {
            const data = await this.orm.call(
                "xas.tuerp.support.request.wizard",
                "get_chat_options",
                []
            );
            this.state.requesterName = data.requester_name || "";
            this.state.aiEnabled = Boolean(data.ai_enabled);
        }
    }

    closeChat() {
        this.state.open = false;
        this.state.minimized = false;
    }

    dismissInvitation() {
        this.state.attention = false;
        browser.localStorage.setItem(this.storageKey, "1");
    }

    toggleMinimized() {
        this.state.minimized = !this.state.minimized;
        if (!this.state.minimized) { this.refreshTickets(); }
    }

    nextFromSubject() {
        if (this.state.subject.trim()) {
            if (this.state.aiEnabled) { this.askAgent(); }
            else { this.state.step = "description"; }
        }
    }

    onSubjectKeydown(event) {
        if (event.key === "Enter") {
            event.preventDefault();
            this.nextFromSubject();
        }
    }

    nextFromDescription() {
        if (this.state.description.trim()) {
            this.state.step = this.state.aiEnabled ? "confirm" : "technician";
        }
    }

    async askAgent() {
        if (this.state.aiBusy || !this.state.subject.trim()) { return; }
        this.state.aiBusy = true;
        this.state.aiError = "";
        this.state.step = "answer";
        this.state.aiAnswer = "";
        this.state.aiSources = [];
        this.state.aiTours = [];
        try {
            const result = await this.orm.call("xas.ai.agent", "ask", [this.state.subject.trim()]);
            this.state.aiAnswer = result.answer;
            this.state.aiSources = result.sources;
            this.state.aiTours = result.tours || [];
        } catch (error) {
            this.state.aiError = error.data?.message || "No pude responder ahora. Puedes crear un ticket.";
        } finally { this.state.aiBusy = false; }
    }

    agentResolved() { this.state.step = "resolved"; }

    async startGuidedTour(tour) {
        // Coder: Giovany Villarreal (giv@analytica.space)
        try {
            // Vuelve a comprobar la aprobación antes de iniciar; no se confía en el chat almacenado.
            await this.orm.call('web_tour.tour', 'get_tour_json_by_name', [tour.name]);
            this.state.minimized = true;
            await this.env.services.tour_service.startTour(tour.name, {
                mode: 'manual', fromDB: true, url: '/tu_erp',
            });
        } catch (error) {
            this.notification.add('No pudimos iniciar el recorrido. Consulta nuevamente al asistente.', {type: 'warning'});
        }
    }

    agentNotResolved() { this.state.step = "escalate"; }

    agentMoreHelp() { this.state.step = "subject"; }

    get unreadCount() {
        return Object.values(this.state.notices).reduce((sum, item) => sum + item.unread_count, 0);
    }

    get technicianTyping() {
        const notice = this.state.notices[this.state.selectedTicket?.id];
        return Boolean(notice && notice.typingUntil > this.state.clock);
    }

    async refreshNotifications() {
        if (this.notificationsLoading || this.destroyed) { return; }
        this.notificationsLoading = true;
        const revision = this.notificationRevision || 0;
        try {
            const started = Date.now();
            const notices = await this.orm.call('xas.ai.agent', 'conversation_notifications', []);
            if (this.destroyed || revision !== (this.notificationRevision || 0)) { return; }
            // El aviso nativo acompaña al contador; los sondeos no repiten una respuesta.
            if (this.notifiedMessages) {
                for (const item of notices) {
                    if (item.unread_count && item.last_unread_id > (this.notifiedMessages[item.id] || 0)) {
                        this.notification.add('El técnico respondió a tu conversación de soporte.', {
                            title: 'Nuevo mensaje de TU ERP', type: 'info',
                            buttons: [{name: 'Ver conversación', onClick: async () => {
                                await this.openChat();
                                await this.showTickets();
                                const ticket = this.state.tickets.find(ticket => ticket.id === item.id);
                                if (ticket) { this.selectTicket(ticket); }
                            }}],
                        });
                    }
                }
            }
            this.notifiedMessages = Object.fromEntries(notices.map(item => [item.id,
                Math.max(item.last_unread_id || 0, this.notifiedMessages?.[item.id] || 0)]));
            this.state.notices = Object.fromEntries(notices.map(item => [item.id,
                {...item, typingUntil: started + item.typing_remaining_ms}]));
        } catch { /* El siguiente sondeo recupera una interrupción temporal. */ }
        finally { this.notificationsLoading = false; if (!this.destroyed) { this.publishNotices(); } }
    }

    publishNotices() {
        this.env.bus.trigger('XAS:SUPPORT-NOTICES', Object.values(this.state.notices));
    }

    async markVisibleRead() {
        const ticket = this.state.selectedTicket;
        const element = this.messagesRef.el;
        if (this.reading || this.destroyed || !this.state.open || this.state.minimized ||
            this.state.step !== 'tickets' || !ticket || !element ||
            document.visibilityState !== 'visible' || !document.hasFocus() ||
            element.scrollHeight - element.scrollTop - element.clientHeight > 24) { return; }
        const notice = this.state.notices[ticket.id] || ticket;
        const messageId = Math.max(0, ...ticket.messages.filter(item => !item.from_customer).map(item => item.id));
        if (!notice.unread_count || messageId <= (notice.read_through_id || 0)) { return; }
        this.reading = true;
        try {
            const updated = await this.orm.call('xas.ai.agent', 'mark_conversation_read', [ticket.id, messageId]);
            if (this.destroyed) { return; }
            this.notificationRevision = (this.notificationRevision || 0) + 1;
            this.state.notices = {...this.state.notices, [ticket.id]:
                {...updated, typingUntil: Date.now() + updated.typing_remaining_ms}};
        } catch { /* Nunca se apaga el aviso si no se confirmó la lectura. */ }
        finally { this.reading = false; if (!this.destroyed) { this.publishNotices(); } }
    }

    async refreshTickets(force = false) {
        if (!this.state.open || this.state.minimized || this.state.step !== "tickets") { return; }
        if (this.refreshing) { this.refreshPending = true; return; }
        this.refreshing = true;
        const revision = this.ticketRevision || 0;
        try {
            const tickets = await this.orm.call("xas.ai.agent", "tickets", []);
            if (this.destroyed || revision !== (this.ticketRevision || 0)) { return; }
            this.state.tickets = tickets.sort((a, b) => b.updated_at.localeCompare(a.updated_at) || b.id - a.id);
            if (this.state.selectedTicket) {
                this.state.selectedTicket = tickets.find(ticket => ticket.id === this.state.selectedTicket.id) || null;
            }
        } catch (error) {
            if (force) { this.notification.add(error.data?.message || "No se pudieron consultar las conversaciones.", {type: "warning"}); }
        } finally {
            this.refreshing = false;
            if (this.refreshPending && !this.destroyed) {
                this.refreshPending = false;
                this.refreshTickets();
            }
        }
    }

    async showTickets() {
        this.state.step = "tickets";
        await this.refreshTickets(true);
    }

    get visibleTickets() {
        return this.state.tickets.filter(ticket => Boolean(ticket.archived) === this.state.showArchived);
    }

    get archivedCount() {
        return this.state.tickets.filter(ticket => ticket.archived).length;
    }

    showConversationList(archived) {
        this.backToTickets();
        this.state.showArchived = archived;
    }

    async toggleTicketArchive(ticket) {
        if (this.state.archiveBusy || this.state.aiBusy) { return; }
        this.state.archiveBusy = true;
        this.ticketRevision = (this.ticketRevision || 0) + 1;
        try {
            const updated = await this.orm.call("xas.ai.agent", "archive_conversation", [ticket.id, !ticket.archived]);
            this.ticketRevision++;
            if (this.destroyed) { return; }
            this.state.tickets = this.state.tickets.map(item => item.id === updated.id ? updated : item);
            if (this.state.selectedTicket?.id === updated.id) { this.state.selectedTicket = updated; }
            this.notification.add(updated.archived ? "Conversación archivada. Puedes consultarla en Archivadas." : "Conversación devuelta a Mis conversaciones.", {type: "success"});
        } catch (error) {
            this.notification.add(error.data?.message || "No se pudo cambiar el archivo de la conversación.", {type: "warning"});
        } finally { this.state.archiveBusy = false; }
    }

    selectTicket(ticket) {
        this.state.selectedTicket = ticket;
        this.lastMessageKey = null;
        this.state.message = "";
        this.state.accessConsent = false;
    }

    backToTickets() {
        this.state.selectedTicket = null;
        this.state.message = "";
        this.state.accessConsent = false;
    }

    formatMessageDate(value) {
        return value ? luxon.DateTime.fromSQL(value, {zone: "utc"}).toLocal().toFormat("dd/MM HH:mm") : "";
    }

    async sendTicketMessage() {
        if (!this.state.selectedTicket || !this.state.message.trim() || this.state.aiBusy || this.state.archiveBusy) { return; }
        this.state.aiBusy = true;
        const id = this.state.selectedTicket.id;
        const body = this.state.message.trim();
        this.ticketRevision = (this.ticketRevision || 0) + 1;
        try {
            const ticket = await this.orm.call("xas.ai.agent", "send_message", [id, body]);
            this.ticketRevision++;
            if (this.state.selectedTicket?.id === id) {
                this.state.selectedTicket = ticket;
                this.state.message = "";
            }
            this.state.tickets = this.state.tickets.map(item => item.id === id ? ticket : item);
        } catch (error) {
            this.notification.add(error.data?.message || "No se pudo enviar el mensaje.", {type: "warning"});
        } finally { this.state.aiBusy = false; }
    }

    async authorizeTicketAccess() {
        if (!this.state.selectedTicket?.can_authorize || !this.state.accessConsent || this.state.aiBusy || this.state.archiveBusy) { return; }
        const id = this.state.selectedTicket.id;
        this.state.aiBusy = true;
        try {
            await this.orm.call("xas.ai.agent", "authorize_access", [
                id, this.state.technicianLogin.trim(), true]);
            if (this.state.selectedTicket?.id === id) {
                this.state.selectedTicket.can_authorize = false;
                this.state.selectedTicket.access_authorized = true;
                this.state.accessConsent = false;
            }
            this.notification.add("Acceso temporal autorizado. El tiempo comienza cuando el técnico entra en tu base.", {type: "success"});
        } catch (error) {
            this.notification.add(error.data?.message || "No se pudo autorizar el acceso.", {type: "warning"});
        } finally { this.state.aiBusy = false; }
    }

    async nextFromTechnician() {
        const technicianLogin = this.state.technicianLogin.trim();
        if (!technicianLogin || this.state.validatingTechnician) {
            return;
        }
        this.state.validatingTechnician = true;
        this.state.technicianError = "";
        try {
            const technician = await this.orm.call(
                "xas.tuerp.support.request.wizard",
                "validate_chat_technician",
                [technicianLogin]
            );
            this.state.technicianLogin = technician.login;
            this.state.technicianName = technician.name;
            this.state.step = "confirm";
        } catch (error) {
            this.state.technicianError =
                error.data?.message ||
                "El usuario del técnico no existe. Verifica y escríbelo correctamente.";
        } finally {
            this.state.validatingTechnician = false;
        }
    }

    onTechnicianKeydown(event) {
        if (event.key === "Enter") {
            event.preventDefault();
            this.nextFromTechnician();
        }
    }

    previousStep() {
        const previous = {
            description: "subject",
            technician: "description",
            confirm: "technician",
        };
        this.state.step = this.state.aiEnabled && this.state.step === "confirm" ? "description" : previous[this.state.step] || "subject";
    }

    async submitRequest() {
        if (this.state.submitting) {
            return;
        }
        this.state.submitting = true;
        try {
            const result = await this.orm.call(
                "xas.tuerp.support.request.wizard",
                "submit_from_chat",
                [],
                {
                    values: {
                        technician_login: this.state.technicianLogin.trim(),
                        subject: this.state.subject.trim(),
                        description: this.state.description.trim(),
                    },
                }
            );
            this.state.resultId = result.id;
            this.state.step = "done";
            this.notification.add("Tu solicitud de soporte quedó registrada.", {
                type: "success",
            });
        } catch (error) {
            this.state.step = this.state.aiEnabled ? "confirm" : "technician";
            this.state.technicianError =
                error.data?.message ||
                "El usuario del técnico no existe. Verifica y escríbelo correctamente.";
            this.notification.add(
                this.state.technicianError,
                { type: "danger", sticky: true }
            );
        } finally {
            this.state.submitting = false;
        }
    }

    startNewRequest() {
        this.state.step = "subject";
        this.state.subject = "";
        this.state.description = "";
        this.state.technicianLogin = "";
        this.state.technicianName = "";
        this.state.technicianError = "";
        this.state.resultId = false;
        this.state.selectedTicket = null;
        this.state.aiAnswer = "";
        this.state.aiSources = [];
        this.state.aiError = "";
    }
}

registry.category("main_components").add("TuErpSupportChatbot", {
    Component: TuErpSupportChatbot,
});
