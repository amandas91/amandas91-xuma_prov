/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { ActionDialog } from "@web/webclient/actions/action_dialog";

// Las acciones target=new usan ActionDialog, no FormViewDialog.
patch(ActionDialog.prototype, {
    setup() {
        super.setup();
        this.initialConfigOrm = useService("orm");
    },
    async dismiss() {
        if (this.props.actionProps?.resModel === "initial.config.wizard") {
            await this.initialConfigOrm.call("initial.config.wizard", "action_dismiss", [[]]);
        }
        return super.dismiss();
    },
});

patch(FormViewDialog.prototype, {
    setup() {
        super.setup();
        this.initialConfigOrm = useService("orm");
    },

    async discardRecord() {
        if (this.props.resModel === "initial.config.wizard" && this.currentResId) {
            await this.initialConfigOrm.call(
                "initial.config.wizard",
                "action_dismiss",
                [[this.currentResId]]
            );
        }
        return super.discardRecord();
    },
});
