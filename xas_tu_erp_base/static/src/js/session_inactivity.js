/** @odoo-module **/

import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { session } from "@web/session";

const ACTIVITY_EVENTS = ["keydown", "pointerdown", "pointermove", "wheel", "touchstart"];
const ACTIVITY_WRITE_INTERVAL = 15000;

export const tuErpSessionInactivityService = {
    dependencies: ["orm"],

    async start(env, { orm }) {
        const minutes = await orm.call(
            "xas.user.connection",
            "get_session_inactivity_minutes",
            []
        );
        const timeoutMs = Math.max(Number(minutes) || 60, 1) * 60 * 1000;
        const storageKey = `tu_erp_last_activity_${session.db}`;
        let lastWrite = 0;
        let logoutStarted = false;

        const readLastActivity = () => Number(browser.localStorage.getItem(storageKey)) || 0;
        const registerActivity = () => {
            const now = Date.now();
            if (now - lastWrite >= ACTIVITY_WRITE_INTERVAL) {
                lastWrite = now;
                browser.localStorage.setItem(storageKey, String(now));
            }
        };
        const checkInactivity = () => {
            if (logoutStarted) {
                return;
            }
            const elapsed = Date.now() - readLastActivity();
            if (elapsed >= timeoutMs) {
                logoutStarted = true;
                browser.localStorage.removeItem(storageKey);
                browser.location.assign("/tu-erp/logout?reason=session_inactivity");
            }
        };

        // Cargar una vista es actividad: evita reutilizar la hora de una sesión anterior.
        browser.localStorage.setItem(storageKey, String(Date.now()));
        lastWrite = Date.now();
        for (const eventName of ACTIVITY_EVENTS) {
            browser.addEventListener(eventName, registerActivity, { passive: true });
        }
        document.addEventListener("visibilitychange", () => {
            if (!document.hidden) {
                checkInactivity();
            }
        });
        browser.setInterval(
            checkInactivity,
            Math.max(1000, Math.min(30000, Math.floor(timeoutMs / 4)))
        );
    },
};

registry.category("services").add("tuErpSessionInactivity", tuErpSessionInactivityService);
