/** @odoo-module **/
// Metadatos del formulario real, exclusivamente en la sesión del revisor de demo.
import { onMounted, onPatched } from '@odoo/owl';
import { patch } from '@web/core/utils/patch';
import { FormController } from '@web/views/form/form_controller';
import { registry } from '@web/core/registry';
import { session } from '@web/session';

patch(FormController.prototype, {
    setup() {
        super.setup(...arguments);
        if (session.xas_help_validation) {
            const stamp = () => {
                if (this.rootRef.el) {
                    this.rootRef.el.dataset.xasModel = this.props.resModel;
                }
            };
            onMounted(stamp);
            onPatched(stamp);
        }
    },
});
registry.category('services').add('xas_tour_browser_identity', {
    start() {
        if (session.xas_help_validation) {
            document.documentElement.dataset.xasTourValidation = session.db;
        }
    },
});
