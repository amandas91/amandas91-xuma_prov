/** @odoo-module **/

import { registry } from "@web/core/registry";
import { download } from "@web/core/network/download";

// La segunda pantalla aparece cuando el navegador recibió el paquete.
registry.category("actions").add("xas_shield_day_zero_download", async (env, action) => {
    await download({
        url: "/web/content",
        data: {
            model: "xas.shield.day.zero",
            id: action.params.wizard,
            field: "backup",
            filename: "AS-Shield-Dia-0.zip",
            download: true,
        },
    });
    return env.services.action.doAction(action.params.dialog);
});

// La contraseña maestra autoriza el inventario y respaldo de todas las bases
// del servicio. Solo vive en memoria y se envía directamente al método RPC.
import { Component, useRef, xml } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";

class DayZeroAuthorization extends Component {
    static components = { Dialog };
    static props = ["close", "wizard", "backupOnly"];
    static template = xml`
        <Dialog title="props.backupOnly ? 'Autorizar generación de respaldos' : 'Autorizar ADMIN para Día 0'">
            <form t-on-submit.prevent="prepare">
                <div t-if="props.backupOnly" class="alert alert-warning">Autoriza la generación de respaldos de las bases de este servicio. El envío a ADMIN requiere una confirmación aparte.</div>
                <div t-else="" class="alert alert-danger">Autoriza una vez a ADMIN para iniciar Día 0 en esta instalación. Aún se requerirán los respaldos y la confirmación final.</div>
                <label for="xas_day_zero_password">Contraseña maestra de Odoo</label>
                <input id="xas_day_zero_password" t-ref="password" class="form-control"
                       type="password" autocomplete="off" required="required"/>
                <button t-ref="submit" class="btn btn-danger mt-3" type="submit">Generar respaldos</button>
            </form>
            <t t-set-slot="footer">
                <button class="btn btn-secondary" t-on-click="props.close">Cancelar</button>
            </t>
        </Dialog>`;

    setup() {
        this.password = useRef("password");
        this.submit = useRef("submit");
        this.orm = useService("orm");
        this.action = useService("action");
    }

    async prepare() {
        const button = this.submit.el;
        button.disabled = true;
        const password = this.password.el.value;
        this.password.el.value = "";
        try {
            const action = await this.orm.call("xas.shield.day.zero", "action_backup",
                                               [[this.props.wizard], password]);
            this.props.close();
            await this.action.doAction(action);
        } finally {
            button.disabled = false;
        }
    }
}

registry.category("actions").add("xas_shield_day_zero_authorize", (env, action) => {
    env.services.dialog.add(DayZeroAuthorization, { wizard: action.params.wizard, backupOnly: Boolean(action.params.backupOnly) });
});
