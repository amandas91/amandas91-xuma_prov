/** @odoo-module **/

import { Component, onMounted, onWillStart, useEffect, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { user } from "@web/core/user";
import { getBrandName } from "@xas_tu_erp_base/js/branding";
import { session } from "@web/session";

class HomeDashboard extends Component {
    static template = "home_dashboard.Dashboard";
    
    // Props que Odoo pasa automáticamente a las client actions
    static props = {
        action: { type: Object, optional: true },
        actionId: { type: Number, optional: true },
        updateActionState: { type: Function, optional: true },
        className: { type: String, optional: true },
        "*": true,
    };

    setup() {
        // Servicios de Odoo
        this.action = useService("action");
        this.menu = useService("menu");
        this.orm = useService("orm");
        this.brandName = getBrandName();
        this.chartCanvas = useRef("salesChart");
        this.chart = null;

        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
        });

        // Estado reactivo con datos del usuario y KPIs
        this.state = useState({
            userName: user.name || "Usuario",
            userEmail: user.login || "",
            userAvatar: this.getUserAvatar(),
            userCompany: user.companyName || "Empresa",
            showCatalogPrompt: false,
            metricsLoading: true,
            salesTotal: 0,
            invoicesTotal: 0,
            invoicesCount: 0,
            operations: 0,
            averageTicket: 0,
            currencyCode: "MXN",
            happeningLoading: true,
            happening: [],
            happeningEyebrow: this.todayEyebrow(),
            happeningMeta: "Buscando pendientes…",
            chartLoading: true,
            chartLabels: [],
            chartSales: [],
            chartPurchases: [],
            chartSalesTotal: 0,
            chartPurchasesTotal: 0,
            chartDifference: 0,
            chartVersion: 0,
            showSales: true,
            showPurchases: true,
            bestsellersLoading: true,
            bestsellers: [],
            bestsellerIds: [],
        });

        useEffect(() => {
            this.renderSalesChart();
            return () => {
                if (this.chart) {
                    this.chart.destroy();
                    this.chart = null;
                }
            };
        }, () => [this.state.chartVersion, this.state.showSales, this.state.showPurchases]);

        onMounted(async () => {
            if (session.tuerp_native_support) {
                await this.action.doAction("sale.action_orders");
                return;
            }
            console.log('✅ Modern Dashboard cargado');
            
            // IMPORTANTE: Verificar wizard PRIMERO
            const hasWizard = await this.checkTuErpWizard();
            
            if (!hasWizard) {
                // Solo cargar el dashboard si NO hay wizard pendiente
                console.log('👤 Usuario:', this.state.userName);
                console.log('📧 Email:', this.state.userEmail);
                console.log('🏢 Empresa:', this.state.userCompany);
                this.setupNavigation();
                this.setupUserMenu();
                await Promise.all([
                    this.loadCatalogPrompt(),
                    this.loadUserData(),
                    this.loadHomeKpis(),
                    this.loadWhatsHappening(),
                    this.loadSalesChart(),
                    this.loadBestsellers(),
                ]);
            } else {
                console.log('🔔 Wizard de configuración pendiente');
            }
        });
    }

    async loadCatalogPrompt() {
        this.state.showCatalogPrompt = await this.orm.call("home.dashboard", "show_catalog_prompt", []);
    }

    async openCatalog() {
        const action = await this.orm.call("initial.config.wizard", "action_open_catalog", []);
        await this.action.doAction(action, { onClose: () => this.loadCatalogPrompt() });
    }

    /**
     * Verificar si existe el wizard de configuración inicial de TU ERP
     */
    async checkTuErpWizard() {
        try {
            console.log('🔍 Verificando wizard de configuración inicial...');
            
            // 1. Verificar si la configuración ya fue completada
            try {
                const attended = await this.orm.call('initial.config.wizard', 'check_config_done', []);
                if (attended) {
                    console.log('✅ Configuración inicial ya completada');
                    return false;
                }
            } catch (e) {
                console.log('⚠️ No se pudo verificar parámetro de configuración');
            }

            // Los registros transitorios se eliminan automáticamente y no sirven
            // como indicador persistente de que el asistente ya fue atendido.

            // 3. Intentar abrir el wizard
            console.log('🚀 Intentando abrir wizard de configuración...');
            
            // Buscar la acción directamente
            const wizardActions = await this.orm.searchRead(
                'ir.actions.act_window',
                [
                    ['res_model', '=', 'initial.config.wizard']
                ],
                ['id', 'name'],
                { limit: 1 }
            );

            if (wizardActions && wizardActions.length > 0) {
                console.log('🚀 Wizard encontrado:', wizardActions[0].name);
                await this.action.doAction(wizardActions[0].id);
                return true; // Wizard abierto
            }

            console.log('✅ No hay wizard pendiente');
            return false;

        } catch (error) {
            console.error('❌ Error verificando wizard:', error);
            // Si hay error, mejor NO mostrar el wizard (continuar normal)
            return false;
        }
    }

    /**
     * Obtener la URL del avatar del usuario
     */
    getUserAvatar() {
        const userId = user.userId;
        return `/web/image/res.users/${userId}/avatar_128`;
    }

    /**
     * Cargar datos completos del usuario
     */
    async loadUserData() {
        try {
            const userId = user.userId;
            const userData = await this.orm.read('res.users', [userId], [
                'name', 
                'login', 
                'company_id',
            ]);

            if (userData && userData.length > 0) {
                const userInfo = userData[0];
                
                this.state.userName = userInfo.name || "Usuario";
                this.state.userEmail = userInfo.login || "";
                this.state.userCompany = userInfo.company_id ? userInfo.company_id[1] : "Empresa";
                this.state.userAvatar = `/web/image/res.users/${userId}/avatar_128?t=${Date.now()}`;
                
                console.log('✅ Datos de usuario cargados:', userInfo);
            }
        } catch (error) {
            console.error('❌ Error al cargar datos del usuario:', error);
            this.state.userName = user.name || "Usuario";
            this.state.userEmail = user.login || "";
        }
    }

    /**
     * KPIs reales del mes en curso (ventas, facturas, operaciones).
     */
    async loadHomeKpis() {
        this.state.metricsLoading = true;
        try {
            const data = await this.orm.call("home.dashboard", "get_home_kpis", []);
            this.state.salesTotal = data?.sales_total || 0;
            this.state.invoicesTotal = data?.invoices_total || 0;
            this.state.invoicesCount = data?.invoices_count || 0;
            this.state.operations = data?.operations || 0;
            this.state.averageTicket = data?.average_ticket || 0;
            this.state.currencyCode = data?.currency?.code || "MXN";
        } catch (error) {
            console.error("❌ Error al cargar KPIs del Home:", error);
        } finally {
            this.state.metricsLoading = false;
        }
    }

    async loadSalesChart() {
        this.state.chartLoading = true;
        try {
            const data = await this.orm.call("home.dashboard", "get_sales_purchases_chart", []);
            this.state.chartLabels = data?.labels || [];
            this.state.chartSales = data?.sales || [];
            this.state.chartPurchases = data?.purchases || [];
            this.state.chartSalesTotal = data?.sales_total || 0;
            this.state.chartPurchasesTotal = data?.purchases_total || 0;
            this.state.chartDifference = data?.difference || 0;
        } catch (error) {
            console.error("❌ Error al cargar la gráfica del Home:", error);
            this.state.chartLabels = [];
            this.state.chartSales = [];
            this.state.chartPurchases = [];
        } finally {
            this.state.chartLoading = false;
            this.state.chartVersion += 1;
        }
    }

    async loadBestsellers() {
        this.state.bestsellersLoading = true;
        try {
            const data = await this.orm.call("home.dashboard", "get_top_sellers", []);
            this.state.bestsellers = data?.items || [];
            this.state.bestsellerIds = data?.product_ids || [];
        } catch (error) {
            console.error("❌ Error al cargar los más vendidos:", error);
            this.state.bestsellers = [];
            this.state.bestsellerIds = [];
        } finally {
            this.state.bestsellersLoading = false;
        }
    }

    async openBestsellers() {
        const ids = this.state.bestsellerIds || [];
        if (!ids.length) {
            return;
        }
        await this.action.doAction({
            type: "ir.actions.act_window",
            name: "Más vendidos",
            res_model: "product.product",
            view_mode: "list,form",
            views: [[false, "list"], [false, "form"]],
            domain: [["id", "in", ids]],
            target: "current",
        });
    }

    toggleChartSeries(series) {
        if (series === "sales") {
            this.state.showSales = !this.state.showSales;
        } else {
            this.state.showPurchases = !this.state.showPurchases;
        }
    }

    renderSalesChart() {
        const canvas = this.chartCanvas.el;
        if (!canvas || this.state.chartLoading || typeof Chart === "undefined") {
            return;
        }
        if (this.chart) {
            this.chart.destroy();
            this.chart = null;
        }
        const format = (value) => this.formatCurrency(value);
        const datasets = [];
        if (this.state.showSales) {
            datasets.push({
                label: "Ventas",
                data: this.state.chartSales,
                borderColor: "#401BA6",
                backgroundColor: "rgba(64, 27, 166, 0.14)",
                fill: true,
                tension: 0.35,
                borderWidth: 2.5,
                pointRadius: 0,
                pointHoverRadius: 4,
            });
        }
        if (this.state.showPurchases) {
            datasets.push({
                label: "Compras",
                data: this.state.chartPurchases,
                borderColor: "#C4B5FD",
                backgroundColor: "rgba(196, 181, 253, 0.28)",
                fill: true,
                tension: 0.35,
                borderWidth: 2.5,
                pointRadius: 0,
                pointHoverRadius: 4,
            });
        }
        this.chart = new Chart(canvas, {
            type: "line",
            data: {
                labels: this.state.chartLabels,
                datasets,
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: "index", intersect: false },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label(context) {
                                return `${context.dataset.label}: ${format(context.parsed.y)}`;
                            },
                        },
                    },
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { color: "#98a2b3", font: { size: 11 } },
                    },
                    y: {
                        beginAtZero: true,
                        grid: { color: "#f0f1f3" },
                        ticks: {
                            color: "#98a2b3",
                            font: { size: 11 },
                            maxTicksLimit: 5,
                            callback(value) {
                                if (Math.abs(value) >= 1000) {
                                    return `${Math.round(value / 1000)}k`;
                                }
                                return value;
                            },
                        },
                    },
                },
            },
        });
    }

    formatSigned(value) {
        const text = this.formatCurrency(value);
        return value > 0 ? `+${text}` : text;
    }

    todayEyebrow() {
        const months = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"];
        const now = new Date();
        return `HOY · ${now.getDate()} ${months[now.getMonth()]}`;
    }

    /**
     * Pendientes de inventario, facturación, compras y caja.
     */
    async loadWhatsHappening() {
        this.state.happeningLoading = true;
        this.state.happeningMeta = "Buscando pendientes…";
        try {
            const data = await this.orm.call("home.dashboard", "get_whats_happening", []);
            this.state.happening = data?.items || [];
            this.state.happeningEyebrow = data?.eyebrow || this.todayEyebrow();
            this.state.happeningMeta = data?.meta || "Sin pendientes";
        } catch (error) {
            console.error("❌ Error al cargar Qué está pasando:", error);
            this.state.happening = [];
            this.state.happeningMeta = "No se pudieron cargar los pendientes";
        } finally {
            this.state.happeningLoading = false;
        }
    }

    async openHappening(item) {
        if (!item?.action) {
            return;
        }
        try {
            await this.action.doAction(item.action);
        } catch (error) {
            console.error("No se pudo abrir el pendiente", item.key, error);
        }
    }

    formatCurrency(value) {
        return new Intl.NumberFormat(undefined, {
            style: "currency",
            currency: this.state.currencyCode || "MXN",
            maximumFractionDigits: 2,
        }).format(value || 0);
    }

    formatNumber(value) {
        return new Intl.NumberFormat(undefined, {
            maximumFractionDigits: 0,
        }).format(value || 0);
    }

    setupNavigation() {
        setTimeout(() => {
            // El sidebar global (WebClient) es dueño de sus clics, incluido el desplegable.
            // Atajos del home (tabs, botones y paneles) reutilizan la misma navegación
            document.querySelectorAll(
                '.xas_home_surface [data-action], .xas_home_quick_tabs button, .xas_home_shortcut'
            ).forEach((item) => {
                if (item.dataset.navBound) {
                    return;
                }
                item.dataset.navBound = "1";
                item.addEventListener('click', async (ev) => {
                    ev.preventDefault();
                    await this.openSidebarItem(item);
                });
            });
        }, 100);
    }

    /**
     * Abre la app por menú raíz (para mostrar secciones) o acción XMLID.
     */
    async openSidebarItem(item) {
        const menuXmlid = item.dataset.menu;
        if (menuXmlid) {
            try {
                const apps = this.menu.getApps();
                let target = apps.find((a) => a.xmlid === menuXmlid);
                if (!target) {
                    for (const app of apps) {
                        const tree = this.menu.getMenuAsTree(app.id);
                        const match = this._findMenuByXmlid(tree, menuXmlid);
                        if (match) {
                            target = match;
                            break;
                        }
                    }
                }
                if (target) {
                    await this.menu.selectMenu(target);
                    return;
                }
            } catch (error) {
                console.warn(`No se pudo abrir el menú ${menuXmlid}:`, error);
            }
        }

        const actionIds = (item.dataset.action || "")
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean);

        for (const xmlid of actionIds) {
            try {
                await this.action.doAction(xmlid);
                return;
            } catch (error) {
                console.warn(`Acción no disponible: ${xmlid}`, error);
            }
        }

        console.error("No se encontró acción ni menú para el ítem del sidebar", item.dataset);
    }

    _findMenuByXmlid(menu, xmlid) {
        if (!menu) {
            return null;
        }
        if (menu.xmlid === xmlid) {
            return menu;
        }
        for (const child of menu.childrenTree || []) {
            const found = this._findMenuByXmlid(child, xmlid);
            if (found) {
                return found;
            }
        }
        return null;
    }

    setupUserMenu() {
        setTimeout(() => {
            const userProfile = document.querySelector('.modern_user_profile');
            
            if (userProfile) {
                userProfile.addEventListener('click', (e) => {
                    e.preventDefault();
                    
                    const userMenuButton = document.querySelector('.o_user_menu button');
                    
                    if (userMenuButton) {
                        userMenuButton.click();
                    } else {
                        this.action.doAction({
                            type: 'ir.actions.act_window',
                            res_model: 'res.users',
                            res_id: user.userId,
                            views: [[false, 'form']],
                            target: 'new',
                        });
                    }
                });
            }

            const settingsButton = document.querySelectorAll('.modern_icon_button')[1];
            if (settingsButton) {
                settingsButton.addEventListener('click', async () => {
                    try {
                        await this.action.doAction('base.action_res_config_settings');
                    } catch (error) {
                        console.error('Error al abrir ajustes:', error);
                    }
                });
            }
            // Notificaciones: las maneja global_header.js (menú nativo MessagingMenu)
        }, 100);
    }
}

registry.category("actions").add("home_dashboard", HomeDashboard);
console.log('✅ HomeDashboard registrado en actions registry');
