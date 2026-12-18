/** @odoo-module **/

import { browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import { onMounted, onPatched, onWillUnmount, useState } from "@odoo/owl";
import { FormController } from "@web/views/form/form_controller";

const STORAGE_KEY = "xas.form.chatter.open";
const WIDTH_STORAGE_KEY = "xas.form.chatter.width";
const BACKDROP_CLASS = "xas_chatter_backdrop";
const RESIZE_HANDLE_CLASS = "xas_chatter_resize_handle";
const DEFAULT_WIDTH_PCT = 30;
const MIN_WIDTH_PCT = 18;
const MAX_WIDTH_PCT = 55;

function _clampWidth(pct) {
    const value = Number(pct);
    if (!Number.isFinite(value)) {
        return DEFAULT_WIDTH_PCT;
    }
    return Math.min(MAX_WIDTH_PCT, Math.max(MIN_WIDTH_PCT, value));
}

function _readStoredWidth() {
    try {
        return _clampWidth(browser.localStorage.getItem(WIDTH_STORAGE_KEY) || DEFAULT_WIDTH_PCT);
    } catch (_e) {
        return DEFAULT_WIDTH_PCT;
    }
}

patch(FormController.prototype, {
    setup() {
        super.setup(...arguments);
        this.xasChatter = useState({
            open: false,
            widthPct: _readStoredWidth(),
        });
        browser.localStorage.setItem(STORAGE_KEY, "0");

        onMounted(() => {
            this._xasSyncChatterPopup();
            this._xasApplyChatterWidth();
        });
        onPatched(() => {
            this._xasSyncChatterPopup();
            this._xasApplyChatterWidth();
        });
        onWillUnmount(() => {
            this._xasDetachResizeListeners();
            this._xasTeardownChatterPopup();
        });
    },

    get hasXasChatter() {
        if (this.env.inDialog) {
            return false;
        }
        return Boolean(this.archInfo?.xmlDoc?.querySelector("chatter"));
    },

    toggleXasChatter() {
        if (!this.hasXasChatter) {
            return;
        }
        if (this.xasChatter.open) {
            this.closeXasChatter();
        } else {
            this.openXasChatter();
        }
    },

    openXasChatter() {
        this.xasChatter.open = true;
        browser.localStorage.setItem(STORAGE_KEY, "1");
        this._xasScheduleLayoutSync();
    },

    closeXasChatter() {
        this.xasChatter.open = false;
        browser.localStorage.setItem(STORAGE_KEY, "0");
        this._xasRestoreChatterNode();
        this._xasTeardownChatterPopup();
        // Limpiar layout YA (no esperar onPatched): evita column/display residual.
        this._xasApplyChatterWidth();
        this._xasScheduleLayoutSync();
    },

    _xasScheduleLayoutSync() {
        if (this._xasLayoutRaf) {
            browser.cancelAnimationFrame(this._xasLayoutRaf);
            this._xasLayoutRaf = null;
        }
        queueMicrotask(() => {
            this._xasSyncChatterPopup();
            this._xasApplyChatterWidth();
        });
        this._xasLayoutRaf = browser.requestAnimationFrame(() => {
            this._xasLayoutRaf = null;
            this._xasSyncChatterPopup();
            this._xasApplyChatterWidth();
        });
    },

    _xasApplyChatterWidth() {
        const root = this.rootRef?.el;
        if (!root) {
            return;
        }
        if (this.hasXasChatter) {
            const pct = _clampWidth(this.xasChatter.widthPct);
            root.style.setProperty("--xas-chatter-width", `${pct}%`);
            root.style.setProperty("--xas-form-width", `${100 - pct}%`);
        }
        // XXL nativo deja .o_form_view_container en 1px; forzamos ancho real.
        this._xasFixXxlContainer(root);
    },

    _xasFixXxlContainer(root) {
        const el = root || this.rootRef?.el;
        if (!el || !el.classList.contains("o_xxl_form_view")) {
            return;
        }
        // Estado OWL (la clase DOM puede ir un frame atrasada).
        const open = Boolean(this.xasChatter?.open);
        el.style.setProperty("flex-flow", "column nowrap", "important");
        el.style.setProperty("width", "100%", "important");

        const container = el.querySelector(":scope > .o_form_view_container")
            || el.querySelector(".o_form_view_container");
        if (container) {
            container.style.setProperty("width", "100%", "important");
            container.style.setProperty("max-width", "none", "important");
            container.style.setProperty("min-width", "0", "important");
            container.style.setProperty("flex", "1 1 0%", "important");
        }
        const content = el.querySelector(".o_content");
        if (content) {
            content.style.setProperty("width", "100%", "important");
            content.style.setProperty("max-width", "none", "important");
        }

        const renderer = el.querySelector(".o_form_renderer");
        if (renderer) {
            renderer.style.setProperty("width", "100%", "important");
            renderer.style.setProperty("max-width", "none", "important");
            renderer.style.setProperty("display", "flex", "important");
            // Siempre reescribir: un column !important residual bloquea el Log.
            renderer.style.setProperty(
                "flex-flow",
                open ? "row nowrap" : "column nowrap",
                "important"
            );
        }

        const formPct = el.style.getPropertyValue("--xas-form-width") || "70%";
        const chatterPct = el.style.getPropertyValue("--xas-chatter-width") || "30%";
        const sheetBg = el.querySelector(".o_form_sheet_bg");
        if (sheetBg) {
            if (open) {
                sheetBg.style.setProperty("width", formPct, "important");
                sheetBg.style.setProperty("max-width", formPct, "important");
                sheetBg.style.setProperty("flex", `1 1 ${formPct}`, "important");
                sheetBg.style.setProperty("min-width", "0", "important");
            } else {
                sheetBg.style.setProperty("width", "100%", "important");
                sheetBg.style.setProperty("max-width", "none", "important");
                sheetBg.style.setProperty("flex", "1 1 auto", "important");
                sheetBg.style.setProperty("min-width", "0", "important");
            }
        }

        const chatter = el.querySelector(".o-mail-Form-chatter") || this._xasChatterMovedEl;
        if (chatter) {
            if (open) {
                chatter.style.setProperty("display", "flex", "important");
                chatter.style.setProperty("visibility", "visible", "important");
                chatter.style.setProperty("width", chatterPct, "important");
                chatter.style.setProperty("max-width", chatterPct, "important");
                chatter.style.setProperty("flex", `0 0 ${chatterPct}`, "important");
                chatter.style.setProperty("min-width", "220px", "important");
            } else {
                // display:none !important para ganar a leftovers de abierto.
                chatter.style.setProperty("display", "none", "important");
                chatter.style.removeProperty("visibility");
                chatter.style.removeProperty("width");
                chatter.style.removeProperty("max-width");
                chatter.style.removeProperty("flex");
                chatter.style.removeProperty("min-width");
            }
        }
    },

    _xasEnsureResizeHandle(chatter) {
        if (window.innerWidth <= 768) {
            return;
        }
        let handle = chatter.querySelector(`:scope > .${RESIZE_HANDLE_CLASS}`);
        if (handle) {
            return handle;
        }
        handle = document.createElement("div");
        handle.className = RESIZE_HANDLE_CLASS;
        handle.setAttribute("role", "separator");
        handle.setAttribute("aria-orientation", "vertical");
        handle.setAttribute("aria-label", "Redimensionar Log");
        handle.title = "Arrastra para cambiar el tamaño";
        handle.addEventListener("pointerdown", (ev) => this._xasOnResizeStart(ev));
        chatter.prepend(handle);
        return handle;
    },

    _xasOnResizeStart(ev) {
        if (!this.xasChatter.open || window.innerWidth <= 768) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();

        const root = this.rootRef?.el;
        const renderer = root?.querySelector(".o_form_renderer");
        if (!renderer) {
            return;
        }

        const startX = ev.clientX;
        const startWidth = _clampWidth(this.xasChatter.widthPct);
        const rendererWidth = renderer.getBoundingClientRect().width || 1;

        this._xasResizeState = { startX, startWidth, rendererWidth };
        document.body.classList.add("xas_chatter_resizing");

        this._xasOnResizeMove = (moveEv) => {
            const state = this._xasResizeState;
            if (!state) {
                return;
            }
            // Arrastrar a la izquierda agranda el chatter; a la derecha lo reduce.
            const deltaPct = ((state.startX - moveEv.clientX) / state.rendererWidth) * 100;
            const next = _clampWidth(state.startWidth + deltaPct);
            this.xasChatter.widthPct = next;
            this._xasApplyChatterWidth();
        };

        this._xasOnResizeEnd = () => {
            this._xasDetachResizeListeners();
            try {
                browser.localStorage.setItem(
                    WIDTH_STORAGE_KEY,
                    String(_clampWidth(this.xasChatter.widthPct))
                );
            } catch (_e) {
                // ignore
            }
        };

        browser.addEventListener("pointermove", this._xasOnResizeMove);
        browser.addEventListener("pointerup", this._xasOnResizeEnd);
        browser.addEventListener("pointercancel", this._xasOnResizeEnd);
    },

    _xasDetachResizeListeners() {
        if (this._xasOnResizeMove) {
            browser.removeEventListener("pointermove", this._xasOnResizeMove);
            this._xasOnResizeMove = null;
        }
        if (this._xasOnResizeEnd) {
            browser.removeEventListener("pointerup", this._xasOnResizeEnd);
            browser.removeEventListener("pointercancel", this._xasOnResizeEnd);
            this._xasOnResizeEnd = null;
        }
        this._xasResizeState = null;
        document.body.classList.remove("xas_chatter_resizing");
    },

    _xasTeardownChatterPopup() {
        document.body.classList.remove("xas_chatter_popup_open");
        document.querySelectorAll(`body > .${BACKDROP_CLASS}`).forEach((el) => el.remove());
        document.querySelectorAll(".xas_chatter_close_btn").forEach((el) => el.remove());
        document.querySelectorAll(`.${RESIZE_HANDLE_CLASS}`).forEach((el) => el.remove());
    },

    _xasRestoreChatterNode() {
        const placeholder = this._xasChatterPlaceholder;
        const chatter = this._xasChatterMovedEl;
        if (placeholder?.parentNode && chatter) {
            placeholder.parentNode.insertBefore(chatter, placeholder);
            placeholder.remove();
        }
        this._xasChatterPlaceholder = null;
        this._xasChatterMovedEl = null;
    },

    _xasMountChatterOnBody(chatter) {
        if (window.innerWidth > 768) {
            return;
        }
        if (chatter.parentElement === document.body) {
            this._xasChatterMovedEl = chatter;
            return;
        }
        if (!this._xasChatterPlaceholder) {
            const placeholder = document.createElement("div");
            placeholder.className = "xas_chatter_placeholder";
            placeholder.style.display = "none";
            chatter.parentNode.insertBefore(placeholder, chatter);
            this._xasChatterPlaceholder = placeholder;
        }
        document.body.appendChild(chatter);
        this._xasChatterMovedEl = chatter;
    },

    _xasEnsureBackdrop() {
        let backdrop = document.body.querySelector(`:scope > .${BACKDROP_CLASS}`);
        if (!backdrop) {
            backdrop = document.createElement("div");
            backdrop.className = BACKDROP_CLASS;
            backdrop.setAttribute("role", "presentation");
            backdrop.addEventListener("click", () => this.closeXasChatter());
            document.body.appendChild(backdrop);
        }
        return backdrop;
    },

    _xasSyncChatterPopup() {
        if (!this.xasChatter.open) {
            this._xasRestoreChatterNode();
            this._xasTeardownChatterPopup();
            return;
        }

        const root = this.rootRef?.el;
        const chatter =
            this._xasChatterMovedEl ||
            root?.querySelector(".o-mail-Form-chatter") ||
            document.body.querySelector(":scope > .o-mail-Form-chatter");
        if (!chatter) {
            return;
        }

        // Popup + backdrop solo en móvil; en desktop el Log va en split.
        if (window.innerWidth <= 768) {
            document.body.classList.add("xas_chatter_popup_open");
            this._xasEnsureBackdrop();
            this._xasMountChatterOnBody(chatter);
        } else {
            document.body.classList.remove("xas_chatter_popup_open");
            document.querySelectorAll(`body > .${BACKDROP_CLASS}`).forEach((el) => el.remove());
            this._xasRestoreChatterNode();
        }

        this._xasEnsureResizeHandle(chatter);

        if (window.innerWidth <= 768 && !chatter.querySelector(":scope > .xas_chatter_close_btn")) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "xas_chatter_close_btn";
            btn.title = "Cerrar";
            btn.setAttribute("aria-label", "Cerrar Log");
            btn.innerHTML = '<i class="fa fa-times" aria-hidden="true"></i>';
            btn.addEventListener("click", (ev) => {
                ev.preventDefault();
                ev.stopPropagation();
                this.closeXasChatter();
            });
            chatter.prepend(btn);
        }
    },

    get className() {
        const result = super.className;
        if (this.hasXasChatter) {
            result.xas_chatter_open = this.xasChatter.open;
            result.xas_chatter_closed = !this.xasChatter.open;
        }
        return result;
    },
});

/* xas asset bust 130 */
