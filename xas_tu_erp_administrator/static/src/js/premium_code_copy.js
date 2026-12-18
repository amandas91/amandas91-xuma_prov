/** @odoo-module **/
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { CopyClipboardCharField, copyClipboardCharField } from "@web/views/fields/copy_clipboard/copy_clipboard_field";
class PremiumCodeCopy extends CopyClipboardCharField {
    static template = "xas_tu_erp_administrator.PremiumCodeCopy";
    setup() {
        super.setup();
        this.copyText = _t("Copiar");
    }
    get copyButtonIcon() { return "fa-copy"; }
}
registry.category("fields").add("xas_premium_code_copy", { ...copyClipboardCharField, component: PremiumCodeCopy });
