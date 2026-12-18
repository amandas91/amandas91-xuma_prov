/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";


export class CertificateAlert extends Component {
    static template = "xas_tu_erp_base.CertificateAlert";
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ missing: false, loaded: false });
        onWillStart(async () => {
            try {
                const status = await this.orm.call(
                    "xas.tuerp.certificate.setup.wizard",
                    "get_certificate_status",
                    []
                );
                this.state.missing = Boolean(status?.missing);
            } catch (error) {
                console.warn("No fue posible consultar el estado de los certificados.", error);
                this.state.missing = false;
            } finally {
                this.state.loaded = true;
            }
        });
    }

    async openWizard() {
        const action = await this.orm.call(
            "xas.tuerp.certificate.setup.wizard",
            "action_open",
            []
        );
        await this.action.doAction(action);
    }
}

registry.category("systray").add(
    "xas_tu_erp_base.certificate_alert",
    { Component: CertificateAlert },
    { sequence: 2 }
);
