/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { TuErpPageHeader } from "@xas_tu_erp_base/js/page_header";

export class TuErpReportDashboard extends Component {
    static template = "xas_tu_erp_base.ReportDashboard";
    static components = { TuErpPageHeader };
    static props = ["*"];

    setup() {
        this.actionService = useService("action");
        this.orm = useService("orm");
        this.notification = useService("notification");
        const today = new Date();
        const monthStart = new Date(today.getFullYear(), today.getMonth(), 1);
        this.state = useState({
            activeReport: "inventory",
            loading: true,
            data: null,
            granularity: "day",
            dateFrom: this.toInputDate(monthStart),
            dateTo: this.toInputDate(today),
        });
        onWillStart(() => this.loadData());
    }

    get headerSubtitle() {
        if (!this.state.data?.company) {
            return "";
        }
        return `Información actual de ${this.state.data.company}`;
    }

    async goBack() {
        try {
            await this.actionService.doAction("xas_home_dashboard.action_home_dashboard", {
                clearBreadcrumbs: true,
            });
        } catch {
            try {
                await this.actionService.restore();
            } catch {
                // Sin destino de retorno
            }
        }
    }

    toInputDate(value) {
        const year = value.getFullYear();
        const month = String(value.getMonth() + 1).padStart(2, "0");
        const day = String(value.getDate()).padStart(2, "0");
        return `${year}-${month}-${day}`;
    }

    async loadData() {
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call(
                "xas.tuerp.report.dashboard",
                "get_report_data",
                [],
                {
                    granularity: this.state.granularity,
                    date_from: this.state.dateFrom,
                    date_to: this.state.dateTo,
                }
            );
            this.state.dateFrom = this.state.data.filters.date_from;
            this.state.dateTo = this.state.data.filters.date_to;
        } catch (error) {
            this.notification.add(
                error.data?.message || "No fue posible cargar los reportes.",
                { type: "danger" }
            );
        } finally {
            this.state.loading = false;
        }
    }

    selectReport(report) {
        this.state.activeReport = report;
    }

    async applyFilters() {
        await this.loadData();
    }

    formatNumber(value, digits = 2) {
        return new Intl.NumberFormat(undefined, {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits,
        }).format(value || 0);
    }

    formatCurrency(value) {
        const code = this.state.data?.currency?.code || "MXN";
        return new Intl.NumberFormat(undefined, {
            style: "currency",
            currency: code,
        }).format(value || 0);
    }

    formatDate(value) {
        if (!value) {
            return "Sin movimientos";
        }
        const normalized = value.includes("T") ? value : value.replace(" ", "T") + "Z";
        return new Intl.DateTimeFormat(undefined, {
            year: "numeric",
            month: "short",
            day: "2-digit",
        }).format(new Date(normalized));
    }

    salesBarWidth(amount) {
        const rows = this.state.data?.sales?.rows || [];
        const maximum = Math.max(...rows.map((row) => row.amount), 0);
        return maximum ? `${Math.max(3, (amount / maximum) * 100)}%` : "0%";
    }
}

registry.category("actions").add("xas_tu_erp_report_dashboard", TuErpReportDashboard);
