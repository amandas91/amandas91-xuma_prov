/** @odoo-module **/
import { registry } from "@web/core/registry";
import { RadioField, radioField } from "@web/views/fields/radio/radio_field";
import { onWillUnmount, useRef } from "@odoo/owl";
export class CreditPackageCards extends RadioField {
    static template = "xas_app_credits.PackageCards";
    setup() {
        super.setup();
        this.cards = useRef("packages");
        onWillUnmount(() => cancelAnimationFrame(this.scrollFrame));
    }
    onChange(item) {
        if (this.props.readonly) return;
        super.onChange(item);
        this.scrollToCheckout();
    }
    scrollToCheckout() {
        if (this.props.readonly) return;
        cancelAnimationFrame(this.scrollFrame);
        this.scrollFrame = requestAnimationFrame(() => {
            const form = this.cards.el?.closest(".xas_credit_client_form");
            const button = form?.querySelector(".xas_credit_checkout button[name='action_purchase']");
            button?.scrollIntoView({
                behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
                block: "center", inline: "nearest",
            });
        });
    }
    info(item) {
        return this.props.record.data.package_cards?.[item[0]] || { name: item[1] };
    }
    money(value) {
        return new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" }).format(value || 0);
    }
}
registry.category("fields").add("xas_credit_package_cards", { ...radioField, component: CreditPackageCards });
