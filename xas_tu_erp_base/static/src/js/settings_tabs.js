/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { onMounted } from "@odoo/owl";
import { SettingsPage } from "@web/webclient/settings_form_view/settings/settings_page";

/**
 * Enlaza los tabs de Ajustes con preventDefault para que el href="#app"
 * no deje la vista atascada en la primera sección.
 */
patch(SettingsPage.prototype, {
    setup() {
        super.setup(...arguments);
        onMounted(() => {
            const root = this.settingsTabRef?.el;
            if (!root || root.dataset.xasTabsBound) {
                return;
            }
            root.dataset.xasTabsBound = "1";
            root.addEventListener(
                "click",
                (ev) => {
                    const tab = ev.target.closest("a.tab");
                    if (!tab || !root.contains(tab)) {
                        return;
                    }
                    const key = tab.dataset.key;
                    if (!key) {
                        return;
                    }
                    ev.preventDefault();
                    ev.stopPropagation();
                    this.onSettingTabClick(key);
                },
                true
            );
        });
    },
});
