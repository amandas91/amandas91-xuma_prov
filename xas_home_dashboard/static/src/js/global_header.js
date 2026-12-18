/** @odoo-module **/

import { Component, onMounted, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { WebClient } from "@web/webclient/webclient";
import { useBus, useService } from "@web/core/utils/hooks";
import { user } from "@web/core/user";
import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { CertificateAlert } from "@xas_tu_erp_base/js/certificate_alert";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";

// Coder: Giovany Villarreal (giv@analytica.space)
class SupportNotifications extends Component {
    static template = "home_dashboard.SupportNotifications";
    static components = { Dropdown, DropdownItem };
    static props = {};
    setup() {
        this.state = useState({ notices: [] });
        this.action = useService("action");
        useBus(this.env.bus, "XAS:SUPPORT-NOTICES", ({detail}) => {
            this.state.notices = detail.filter(item => item.unread_count > 0);
        });
        onMounted(() => this.env.bus.trigger("XAS:SUPPORT-NOTICES-REQUEST"));
    }
    get count() { return this.state.notices.reduce((sum, item) => sum + item.unread_count, 0); }
    openConversation(id) { this.env.bus.trigger("XAS:SUPPORT-OPEN", {id}); }
    openMessaging() {
        // Navega con el servicio nativo, sin clicar un control oculto en móvil.
        this.action.doAction("mail.action_discuss");
    }
}

// The custom header owns this control, not the invisible native user-menu overlay.
registry.category("systray").remove("xas_tu_erp_base.certificate_alert");
WebClient.components = { ...WebClient.components, CertificateAlert, SupportNotifications };

// Parchear WebClient para agregar funcionalidad al header
patch(WebClient.prototype, {
    setup() {
        super.setup();
        this.mobileNavigation = useState({ open: false });
        this.tuerpNativeSupport = Boolean(session.tuerp_native_support);
        if (this.tuerpNativeSupport) {
            document.body.classList.add("xas_native_support");
        }

        this.homeNavigation = useService("tuerp_home_navigation");
        this.action = useService("action");
        this.orm = useService("orm");
        this.menu = useService("menu");
        this.notification = useService("notification");

        onMounted(() => {
            if (!this.tuerpNativeSupport) {
                this.setupGlobalHeader();
            }
        });
    },

    toggleMobileNavigation() {
        this._setMobileNavigation(!this.mobileNavigation.open);
    },

    closeMobileNavigation() {
        this._setMobileNavigation(false);
    },

    _setMobileNavigation(open) {
        this.mobileNavigation.open = open;
        // Bloquea el scroll del contenido detrás del cajón.
        document.body.classList.toggle("xas-mobile-nav-open", open);
    },

    onMobileNavigationKeydown(event) {
        if (event.key === "Escape") {
            this.closeMobileNavigation();
        }
    },

    setupGlobalHeader() {
        setTimeout(() => {
            this.syncUserProfile();
            this.setupGlobalSearch();

            this.setupHeaderLogo();
            this.setupSidebarNavigation();
            this.setupSidebarToggle();
        }, 300);
    },

    setupHeaderLogo() {
        const logoBtn =
            document.querySelector(".modern_sidebar_logo_btn") ||
            document.querySelector(".modern_header_logo");
        if (!logoBtn || logoBtn.dataset.bound) {
            return;
        }
        logoBtn.dataset.bound = "1";
        logoBtn.addEventListener("click", (ev) => {
            ev.preventDefault();
            const appsMenu = document.querySelector(".o_main_navbar > .o_navbar_apps_menu");
            const nativeApps =
                appsMenu?.querySelector("button") ||
                document.querySelector(".o_navbar_apps_menu button") ||
                document.querySelector(".o_menu_toggle");
            if (!nativeApps) {
                return;
            }

            // Anclar el popover a la derecha del sidebar.
            if (appsMenu) {
                const logoRect = logoBtn.getBoundingClientRect();
                const sidebar = document.querySelector(".modern_sidebar");
                let left = 65;
                if (window.matchMedia("(max-width: 768px)").matches) {
                    // En móvil el cajón se cierra al tocar el logo.
                    left = 8;
                } else if (sidebar) {
                    left = Math.round(sidebar.getBoundingClientRect().right) + 1;
                }
                appsMenu.classList.add("xas-apps-menu-anchor");
                appsMenu.style.setProperty("left", `${left}px`, "important");
                appsMenu.style.setProperty("top", `${logoRect.top}px`, "important");
                appsMenu.style.setProperty("width", "1px", "important");
                appsMenu.style.setProperty("height", `${Math.max(logoRect.height, 40)}px`, "important");
            }

            nativeApps.click();
        });
    },

    /**
     * El riel abre cada módulo. Sus secciones viven en el panel de al lado.
     */
    setupSidebarNavigation() {
        const sidebar = document.querySelector(".modern_sidebar");
        if (!sidebar || sidebar.dataset.navBound) {
            return;
        }
        sidebar.dataset.navBound = "1";
        this._lastSidebarApp = null;

        document.querySelectorAll(".modern_sidebar_group").forEach((group) => {
            this._ensureSubmenu(group);
        });

        sidebar.addEventListener("click", (ev) => this._onSidebarClick(ev), true);

        this._syncSidebarApp();
        this.env.bus.addEventListener("MENUS:APP-CHANGED", () => this._syncSidebarApp());
        this.env.bus.addEventListener("ACTION_MANAGER:UI-UPDATED", () => this._highlightCurrentSection());
    },

    async _onSidebarClick(ev) {
        const menuEl = ev.currentTarget;
        if (ev.target.closest(".modern_sidebar_toggle, .modern_sidebar_logo_btn")) {
            return;
        }
        const branchBtn = ev.target.closest(".modern_sidebar_subitem--branch");
        if (branchBtn && menuEl.contains(branchBtn)) {
            ev.preventDefault();
            ev.stopPropagation();
            this._toggleBranch(branchBtn);
            return;
        }

        const leaf = ev.target.closest(".modern_sidebar_subitem");
        if (leaf && menuEl.contains(leaf)) {
            ev.preventDefault();
            await this._openSubitem(leaf);
            return;
        }

        const item = ev.target.closest(".modern_sidebar_item");
        if (!item || !menuEl.contains(item)) {
            return;
        }

        const group = item.closest(".modern_sidebar_group");
        if (group && !group.classList.contains("modern_sidebar_group--flat")) {
            ev.preventDefault();
            ev.stopPropagation();
            await this._toggleGroup(group, item);
            return;
        }

        this._markSidebarItem(item);
        if (!group || group.classList.contains("modern_sidebar_group--flat")) {
            document.querySelectorAll(".modern_sidebar_group.is-open").forEach((other) => {
                this._setGroupOpen(other, false);
            });
        }
        if (group && !group.classList.contains("modern_sidebar_group--flat")) {
            document.querySelectorAll(".modern_sidebar_group.is-open").forEach((other) => {
                if (other !== group) {
                    this._setGroupOpen(other, false);
                }
            });
            this._ensureSubmenu(group);
            this._setGroupOpen(group, true);
            this._lastSidebarApp = group.dataset.menu || null;
        }
        await this.openSidebarItem(item);
    },

    _markSidebarItem(item) {
        document.querySelectorAll(".modern_sidebar_item.active").forEach((el) => el.classList.remove("active"));
        item.classList.add("active");
    },

    async _toggleGroup(group, item) {
        const willOpen = !group.classList.contains("is-open");
        document.querySelectorAll(".modern_sidebar_group.is-open").forEach((other) => {
            if (other !== group) {
                this._setGroupOpen(other, false);
            }
        });
        this._markSidebarItem(item);
        if (!willOpen) {
            this._setGroupOpen(group, false);
            return;
        }
        this._ensureSubmenu(group);
        this._setGroupOpen(group, true);
        this._lastSidebarApp = group.dataset.menu || null;
        const current = this.menu.getCurrentApp?.();
        if (current?.xmlid !== group.dataset.menu) {
            await this.openSidebarItem(item);
        } else {
            this._highlightCurrentSection();
        }
    },

    _setGroupOpen(group, open) {
        group.classList.toggle("is-open", open);
        const btn = group.querySelector(":scope > .modern_sidebar_item");
        if (btn) {
            btn.setAttribute("aria-expanded", open ? "true" : "false");
        }
        if (open) {
            this._showPanel(group);
            return;
        }
        if (!document.querySelector(".modern_sidebar_group.is-open")) {
            this._hidePanel();
        }
    },

    _showPanel(group) {
        this._ensureSubmenu(group);
        const panel = document.querySelector(".modern_sidebar_panel");
        const body = panel?.querySelector(".modern_sidebar_panel_body");
        const title = panel?.querySelector(".modern_sidebar_panel_title");
        if (!panel || !body || !group._submenu || group.classList.contains("modern_sidebar_group--flat")) {
            this._hidePanel();
            return;
        }
        if (title) {
            title.textContent = group.querySelector(".modern_sidebar_label")?.textContent || "";
        }
        if (group._submenu.parentElement !== body) {
            body.replaceChildren(group._submenu);
        }
        group._submenu.hidden = false;
        panel.hidden = false;
        document.body.classList.add("xas-sidebar-panel-open");
    },

    _hidePanel() {
        const panel = document.querySelector(".modern_sidebar_panel");
        if (panel) {
            panel.hidden = true;
        }
        document.body.classList.remove("xas-sidebar-panel-open");
    },

    _toggleBranch(btn) {
        const branch = btn.closest(".modern_sidebar_branch");
        const submenu = branch?.querySelector(":scope > .modern_sidebar_submenu");
        if (!branch || !submenu) {
            return;
        }
        const open = !branch.classList.contains("is-open");
        branch.classList.toggle("is-open", open);
        submenu.hidden = !open;
        btn.setAttribute("aria-expanded", open ? "true" : "false");
    },

    async _openSubitem(btn) {
        const menu = this.menu.getMenu?.(Number(btn.dataset.menuId));
        if (!menu) {
            return;
        }
        document.querySelectorAll(".modern_sidebar_subitem.active").forEach((el) => el.classList.remove("active"));
        btn.classList.add("active");
        const group = document.querySelector(".modern_sidebar_group.is-open");
        const appBtn = group?.querySelector(":scope > .modern_sidebar_item");
        if (appBtn) {
            this._markSidebarItem(appBtn);
        }
        await this.menu.selectMenu(menu);
        if (window.matchMedia("(max-width: 768px)").matches) {
            this.closeMobileNavigation();
        }
    },

    _ensureSubmenu(group) {
        if (group._submenu?.dataset.built) {
            return;
        }
        const submenu = document.createElement("div");
        submenu.className = "modern_sidebar_submenu";
        const menu = this._resolveMenu(group.dataset.menu);
        submenu.dataset.built = "1";
        group._submenu = submenu;
        if (!menu) {
            group.classList.add("modern_sidebar_group--flat");
            return;
        }
        const tree = this.menu.getMenuAsTree(menu.id);
        const children = (tree.childrenTree || []).filter((child) => this._isMenuVisible(child));
        for (const child of children) {
            const node = this._renderMenuNode(child, 0);
            if (node) {
                submenu.appendChild(node);
            }
        }
        if (!submenu.childElementCount) {
            group.classList.add("modern_sidebar_group--flat");
        }
    },

    _isMenuVisible(node) {
        if (!node?.name) {
            return false;
        }
        if (node.actionID) {
            return true;
        }
        return (node.childrenTree || []).some((child) => this._isMenuVisible(child));
    },

    _renderMenuNode(node, depth) {
        const children = (node.childrenTree || []).filter((child) => this._isMenuVisible(child));
        if (children.length) {
            const branch = document.createElement("div");
            branch.className = "modern_sidebar_branch";
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "modern_sidebar_subitem modern_sidebar_subitem--branch";
            btn.setAttribute("aria-expanded", "false");
            btn.style.setProperty("--xas-menu-depth", String(depth));
            const label = document.createElement("span");
            label.className = "modern_sidebar_subitem_label";
            label.textContent = node.name;
            const chevron = document.createElement("i");
            chevron.className = "fa fa-angle-down modern_sidebar_chevron";
            chevron.setAttribute("aria-hidden", "true");
            btn.append(label, chevron);
            const nested = document.createElement("div");
            nested.className = "modern_sidebar_submenu";
            nested.hidden = true;
            for (const child of children) {
                const childNode = this._renderMenuNode(child, depth + 1);
                if (childNode) {
                    nested.appendChild(childNode);
                }
            }
            branch.append(btn, nested);
            return branch;
        }
        if (!node.actionID) {
            return null;
        }
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "modern_sidebar_subitem";
        btn.dataset.menuId = String(node.id);
        btn.dataset.actionId = String(node.actionID);
        btn.title = node.name;
        btn.style.setProperty("--xas-menu-depth", String(depth));
        btn.textContent = node.name;
        return btn;
    },

    _syncSidebarApp() {
        const action = this.action?.currentController?.action;
        const app = this.menu.getCurrentApp?.();
        const xmlid = app?.xmlid || "";
        const actionXmlid = action?.xml_id || action?.xmlid;
        const isHome = action?.tag === "home_dashboard"
            || actionXmlid === "xas_home_dashboard.action_home_dashboard"
            || xmlid === "xas_home_dashboard.menu_home_dashboard_root";

        if (isHome || !xmlid) {
            document.querySelectorAll(".modern_sidebar_item.active").forEach((el) => el.classList.remove("active"));
            document.querySelector('.modern_sidebar_item[data-action="xas_home_dashboard.action_home_dashboard"]')?.classList.add("active");
            if (this._lastSidebarApp !== "home") {
                document.querySelectorAll(".modern_sidebar_group.is-open").forEach((group) => {
                    this._setGroupOpen(group, false);
                });
                this._lastSidebarApp = "home";
            }
            return;
        }

        const group = [...document.querySelectorAll(".modern_sidebar_group")].find(
            (el) => el.dataset.menu === xmlid
        );
        if (!group) {
            return;
        }
        const appBtn = group.querySelector(":scope > .modern_sidebar_item");
        if (appBtn) {
            this._markSidebarItem(appBtn);
        }
        if (group.classList.contains("modern_sidebar_group--flat")) {
            if (this._lastSidebarApp !== xmlid) {
                document.querySelectorAll(".modern_sidebar_group.is-open").forEach((other) => {
                    this._setGroupOpen(other, false);
                });
                this._lastSidebarApp = xmlid;
            }
            return;
        }
        if (this._lastSidebarApp !== xmlid) {
            document.querySelectorAll(".modern_sidebar_group.is-open").forEach((other) => {
                if (other !== group) {
                    this._setGroupOpen(other, false);
                }
            });
            this._ensureSubmenu(group);
            this._setGroupOpen(group, true);
            this._lastSidebarApp = xmlid;
        }
        this._highlightCurrentSection();
    },

    _highlightCurrentSection() {
        const action = this.action?.currentController?.action;
        const actionId = action?.id;
        if (!actionId) {
            return;
        }
        const group = document.querySelector(".modern_sidebar_group.is-open");
        const match = [...(group?._submenu?.querySelectorAll(".modern_sidebar_subitem[data-action-id]") || [])].find(
            (el) => el.dataset.actionId === String(actionId)
        );
        if (!match) {
            return;
        }
        document.querySelectorAll(".modern_sidebar_subitem.active").forEach((el) => el.classList.remove("active"));
        match.classList.add("active");
        let branch = match.parentElement?.closest(".modern_sidebar_branch");
        while (branch) {
            branch.classList.add("is-open");
            const submenu = branch.querySelector(":scope > .modern_sidebar_submenu");
            if (submenu) {
                submenu.hidden = false;
            }
            const toggle = branch.querySelector(":scope > .modern_sidebar_subitem--branch");
            toggle?.setAttribute("aria-expanded", "true");
            branch = branch.parentElement?.closest(".modern_sidebar_branch");
        }
    },

    _resolveMenu(menuXmlid) {
        if (!menuXmlid) {
            return null;
        }
        const apps = this.menu.getApps?.() || [];
        const direct = apps.find((app) => app.xmlid === menuXmlid);
        if (direct) {
            return direct;
        }
        for (const app of apps) {
            const tree = this.menu.getMenuAsTree(app.id);
            const match = this._findMenuByXmlid(tree, menuXmlid);
            if (match) {
                return match;
            }
        }
        return null;
    },

    setupSidebarToggle() {
        const sidebar = document.querySelector(".modern_sidebar");
        const toggle = document.querySelector(".modern_sidebar_toggle");
        if (!sidebar || !toggle || toggle.dataset.bound) {
            return;
        }
        toggle.dataset.bound = "1";

        const STORAGE_KEY = "xas.sidebar.collapsed";
        const apply = (collapsed) => {
            document.body.classList.toggle("xas-sidebar-collapsed", collapsed);
            toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
            toggle.setAttribute("title", collapsed ? "Mostrar menú" : "Ocultar menú");
            toggle.setAttribute("aria-label", collapsed ? "Mostrar menú" : "Ocultar menú");
            const label = toggle.querySelector(".modern_sidebar_toggle_label");
            if (label) {
                label.textContent = collapsed ? "Mostrar" : "Ocultar";
            }
            try {
                localStorage.setItem(STORAGE_KEY, collapsed ? "1" : "0");
            } catch (_e) {
                // ignore
            }
        };

        let collapsed = false;
        try {
            collapsed = localStorage.getItem(STORAGE_KEY) === "1";
        } catch (_e) {
            collapsed = false;
        }
        apply(collapsed);

        toggle.addEventListener("click", (ev) => {
            ev.preventDefault();
            if (window.matchMedia("(max-width: 768px)").matches) {
                this.closeMobileNavigation();
                return;
            }
            apply(!document.body.classList.contains("xas-sidebar-collapsed"));
        });
    },

    async openSidebarItem(item) {
        if (item.dataset.action === "xas_home_dashboard.action_home_dashboard" || item.dataset.menu === "xas_home_dashboard.menu_home_dashboard_root") {
            return this.homeNavigation.goHome();
        }
        const menuXmlid = item.dataset.menu;
        if (menuXmlid) {
            try {
                const target = this._resolveMenu(menuXmlid);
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
    },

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
    },

    async syncUserProfile() {
        const customProfile = document.querySelector('.modern_user_profile_trigger');

        if (customProfile) {
            const userId = user.userId;
            const userName = user.name || 'Usuario';
            const userCompany = user.companyName || 'Empresa';
            const avatarUrl = `/web/image/res.users/${userId}/avatar_128?t=${Date.now()}`;

            let plan = { name: 'Sin plan', color: '#6C757D' };

            try {
                const result = await this.orm.call(
                    "xas.user.connection", "get_current_plan", []
                );
                plan = {
                    name: result?.name || 'Sin plan',
                    color: /^#[0-9A-Fa-f]{6}$/.test(result?.color || '')
                        ? result.color
                        : '#6C757D',
                };
            } catch (error) {
                console.warn('No fue posible consultar el plan para el encabezado.', error);
            }

            const avatarWrapper = document.createElement('span');
            avatarWrapper.className = 'modern_user_avatar_wrapper';
            const avatar = document.createElement('img');
            avatar.className = 'modern_user_avatar';
            avatar.src = avatarUrl;
            avatar.alt = 'Avatar';
            avatar.onerror = () => {
                avatar.src = '/web/static/img/user_menu_avatar.png';
            };
            avatarWrapper.appendChild(avatar);

            const userInfo = document.createElement('span');
            userInfo.className = 'modern_user_info';
            const nameElement = document.createElement('span');
            nameElement.className = 'modern_user_name';
            nameElement.textContent = userName;
            const companyElement = document.createElement('span');
            companyElement.className = 'modern_user_role';
            companyElement.textContent = userCompany;
            const planElement = document.createElement('span');
            planElement.className = 'modern_user_plan_badge';
            planElement.textContent = plan.name;
            planElement.style.setProperty('--xas-plan-badge-color', plan.color);
            userInfo.append(nameElement, companyElement, planElement);

            customProfile.replaceChildren(avatarWrapper, userInfo);

            // El perfil visible es el único control interactivo. El trigger nativo
            // conserva el anclaje del dropdown, sin invadir el asistente vecino.
            const profileAnchor = document.querySelector(".o_user_menu > button");
            if (profileAnchor) {
                profileAnchor.tabIndex = -1;
            }
            // Abrir el menú nativo (estados, preferencias, cerrar sesión, etc.)
            customProfile.style.pointerEvents = "auto";
            if (!customProfile.dataset.menuBound) {
                customProfile.dataset.menuBound = "1";
                customProfile.addEventListener("click", (ev) => {
                    ev.preventDefault();
                    ev.stopPropagation();
                    const nativeBtn = document.querySelector(".o_user_menu button");
                    if (nativeBtn) {
                        setTimeout(() => nativeBtn.click(), 0);
                    }
                });
            }
        }
    },

    setupGlobalSearch() {
        const searchInput = document.querySelector('.modern_search_input');
        if (!searchInput || searchInput.dataset.bound) {
            return;
        }
        searchInput.dataset.bound = "1";
        searchInput.placeholder = "Buscar app, SO o factura...";

        searchInput.addEventListener('keydown', async (e) => {
            if (e.key !== 'Enter') {
                return;
            }
            e.preventDefault();
            const query = searchInput.value.trim();
            if (!query) {
                return;
            }
            searchInput.disabled = true;
            try {
                await this.runGlobalSearch(query);
            } finally {
                searchInput.disabled = false;
                searchInput.focus();
            }
        });
    },

    /**
     * Busca apps por nombre y documentos (SO / factura / compra) por referencia.
     */
    async runGlobalSearch(query) {
        const app = this._findAppByQuery(query);
        const looksLikeDoc = this._looksLikeDocumentRef(query);

        // Preferir documento si parece una referencia (S00003, INV/..., etc.)
        if (looksLikeDoc || !app) {
            const opened = await this._openDocumentByQuery(query);
            if (opened) {
                return;
            }
        }

        if (app) {
            await this.menu.selectMenu(app);
            return;
        }

        this.notification.add(
            `Sin resultados para “${query}”. Prueba el nombre de una app o un número de SO/factura.`,
            { type: "warning" }
        );
    },

    _normalizeSearchText(value) {
        return String(value || "")
            .toLowerCase()
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "");
    },

    _findAppByQuery(query) {
        const q = this._normalizeSearchText(query);
        const apps = this.menu.getApps() || [];
        const scored = apps
            .map((app) => {
                const name = this._normalizeSearchText(app.name);
                let score = 0;
                if (name === q) {
                    score = 100;
                } else if (name.startsWith(q)) {
                    score = 80;
                } else if (name.includes(q)) {
                    score = 50;
                } else if (q.length >= 3 && name.split(/\s+/).some((w) => w.startsWith(q))) {
                    score = 40;
                }
                return { app, score };
            })
            .filter((row) => row.score > 0)
            .sort((a, b) => b.score - a.score);

        return scored[0]?.app || null;
    },

    _looksLikeDocumentRef(query) {
        const q = query.trim();
        if (/^\d{1,10}$/.test(q)) {
            return true;
        }
        // S00003, SO001, P00012, INV/2024/0001, etc.
        return /^(s|so|p|po|inv|f|fac|bill|r|rfq)[\w\-/]*$/i.test(q) || /[\/\-]/.test(q);
    },

    async _openDocumentByQuery(query) {
        const models = [
            {
                model: "sale.order",
                label: "Cotización / Orden de venta",
                domain: [["name", "ilike", query]],
            },
            {
                model: "account.move",
                label: "Factura",
                domain: [
                    "&",
                    [
                        "move_type",
                        "in",
                        ["out_invoice", "out_refund", "in_invoice", "in_refund", "out_receipt", "in_receipt"],
                    ],
                    "|",
                    ["name", "ilike", query],
                    ["ref", "ilike", query],
                ],
            },
            {
                model: "purchase.order",
                label: "Orden de compra",
                domain: [["name", "ilike", query]],
            },
        ];

        const hits = [];
        for (const entry of models) {
            try {
                const rows = await this.orm.searchRead(
                    entry.model,
                    entry.domain,
                    ["id", "name", "display_name"],
                    { limit: 8, order: "id desc" }
                );
                for (const row of rows) {
                    hits.push({
                        ...entry,
                        id: row.id,
                        name: row.display_name || row.name,
                    });
                }
            } catch (error) {
                // Modelo sin acceso o no instalado
                console.debug(`Búsqueda global: omitiendo ${entry.model}`, error);
            }
        }

        if (!hits.length) {
            return false;
        }

        const exact = hits.find(
            (h) => (h.name || "").toLowerCase() === query.toLowerCase()
        );
        const target = exact || hits[0];

        if (hits.length === 1 || exact) {
            await this.action.doAction({
                type: "ir.actions.act_window",
                res_model: target.model,
                res_id: target.id,
                views: [[false, "form"]],
                target: "current",
                name: target.name,
            });
            return true;
        }

        const byModel = {};
        for (const hit of hits) {
            byModel[hit.model] = byModel[hit.model] || [];
            byModel[hit.model].push(hit);
        }
        const primaryModel = Object.keys(byModel).sort(
            (a, b) => byModel[b].length - byModel[a].length
        )[0];
        const group = byModel[primaryModel];
        const meta = models.find((m) => m.model === primaryModel);

        await this.action.doAction({
            type: "ir.actions.act_window",
            res_model: primaryModel,
            name: `${meta?.label || primaryModel}: ${query}`,
            views: [
                [false, "list"],
                [false, "form"],
            ],
            domain: [["id", "in", group.map((g) => g.id)]],
            target: "current",
        });
        return true;
    },

    setupNotifications() {
        const notifBtn = document.querySelector(".modern_notifications_btn");
        if (!notifBtn || notifBtn.dataset.bound) {
            return;
        }
        notifBtn.dataset.bound = "1";

        const findMessagingItem = () =>
            document.querySelector(".o_menu_systray .o-mail-DiscussSystray-class") ||
            [...document.querySelectorAll(".o_menu_systray > *")].find(
                (el) =>
                    el.querySelector?.('i[aria-label="Messages"]') ||
                    el.querySelector?.("i.fa-comments")
            );

        const findMessagingButton = () => {
            const item = findMessagingItem();
            return (
                item?.querySelector("button.o-dropdown") ||
                item?.querySelector("button.dropdown-toggle") ||
                item?.querySelector("button") ||
                document.querySelector('.o_menu_systray i[aria-label="Messages"]')?.closest("button") ||
                document.querySelector(".o_menu_systray i.fa-comments")?.closest("button")
            );
        };

        const placeNativeMessaging = () => {
            const item = findMessagingItem();
            if (!item) {
                return false;
            }
            const rect = notifBtn.getBoundingClientRect();
            if (!rect.width || !rect.height) {
                return false;
            }
            item.classList.add("xas_systray_messaging");
            Object.assign(item.style, {
                position: "fixed",
                top: `${rect.top}px`,
                left: `${rect.left}px`,
                width: `${Math.max(rect.width, 42)}px`,
                height: `${Math.max(rect.height, 42)}px`,
                margin: "0",
                padding: "0",
                zIndex: "1085",
                opacity: "0",
                pointerEvents: "auto",
                overflow: "visible",
            });
            // La campana visual no captura el clic: lo recibe el menú nativo encima.
            notifBtn.style.pointerEvents = "none";
            const btn = findMessagingButton();
            if (btn) {
                Object.assign(btn.style, {
                    width: "100%",
                    height: "100%",
                    margin: "0",
                    padding: "0",
                    cursor: "pointer",
                });
            }
            return true;
        };

        const syncBadge = () => {
            const badge = notifBtn.querySelector(".badge");
            if (!badge) {
                return;
            }
            const nativeCounter = document.querySelector(
                ".o-mail-MessagingMenu-counter, .xas_systray_messaging .badge.rounded-pill"
            );
            const count = (nativeCounter?.textContent || "").trim();
            if (count && count !== "0") {
                badge.textContent = count;
                badge.style.display = "";
            } else {
                badge.textContent = "";
                badge.style.display = "none";
            }
        };

        // Fallback: si el overlay aún no existe, abrir en el siguiente tick
        // (evita que el mismo click cierre el popover por click-away).
        notifBtn.addEventListener(
            "click",
            (ev) => {
                ev.preventDefault();
                ev.stopPropagation();
                placeNativeMessaging();
                const nativeBtn = findMessagingButton();
                if (!nativeBtn) {
                    return;
                }
                setTimeout(() => nativeBtn.click(), 0);
            },
            true
        );

        let tries = 0;
        const ensureReady = () => {
            if (placeNativeMessaging()) {
                syncBadge();
                return;
            }
            tries += 1;
            if (tries < 40) {
                setTimeout(ensureReady, 250);
            }
        };
        ensureReady();

        window.addEventListener("resize", () => placeNativeMessaging());
        const systray = document.querySelector(".o_menu_systray");
        if (systray) {
            const observer = new MutationObserver(() => {
                placeNativeMessaging();
                syncBadge();
            });
            observer.observe(systray, {
                subtree: true,
                childList: true,
                characterData: true,
            });
        }
    },
});
