/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { AlertDialog, ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { register_payment_method } from "@point_of_sale/app/services/pos_store";
import { ask, makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
import { patch } from "@web/core/utils/patch";
import { onMounted } from "@odoo/owl";

const POLL_INTERVAL = 2000;
const POLL_ATTEMPTS = 150;

const wait = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));

class MercadoPagoPayment extends PaymentInterface {
    _line(uuid) {
        return this.pos.getOrder().payment_ids.find((line) => line.uuid === uuid);
    }

    _showError(body, title = _t("Mercado Pago")) {
        this.env.services.dialog.add(AlertDialog, { title, body: String(body) });
    }

    _errorMessage(error) {
        return error?.data?.message || error?.message || String(error);
    }
}

export class MercadoPagoSmartPayment extends MercadoPagoPayment {
    setup() {
        super.setup(...arguments);
        this.orderIds = new Map();
    }

    async sendPaymentRequest(uuid) {
        const line = this._line(uuid);
        if (!line || line.amount <= 0) {
            this._showError(_t("El importe debe ser mayor que cero."));
            return false;
        }
        line.setPaymentStatus("waiting");
        try {
            const result = await this.pos.data.call(
                "pos.payment.method",
                "mercado_pago_smart_create_order",
                [[this.payment_method_id.id], line.amount, `POS_${uuid}`]
            );
            if (!result.id) {
                throw new Error(_t("Mercado Pago no devolvió una orden válida."));
            }
            this.orderIds.set(uuid, result.id);
            line.transaction_id = result.payment_id || result.id;
            line.setPaymentStatus("waitingCard");
            return await this._poll(uuid, result.id);
        } catch (error) {
            line.setPaymentStatus("retry");
            this._showError(this._errorMessage(error));
            return false;
        }
    }

    async _poll(uuid, orderId) {
        const line = this._line(uuid);
        for (let attempt = 0; attempt < POLL_ATTEMPTS; attempt++) {
            await wait(POLL_INTERVAL);
            if (!this._line(uuid)) {
                return false;
            }
            const result = await this.pos.data.silentCall(
                "pos.payment.method",
                "mercado_pago_smart_get_order",
                [[this.payment_method_id.id], orderId]
            );
            if (result.approved) {
                line.transaction_id = result.payment_id || orderId;
                line.setReceiptInfo(
                    `${_t("Mercado Pago Point Smart")}\n${_t("Referencia")}: ${line.transaction_id}`
                );
                line.setPaymentStatus("done");
                this.orderIds.delete(uuid);
                return true;
            }
            if (result.failed) {
                line.setPaymentStatus("retry");
                this.orderIds.delete(uuid);
                this._showError(result.status_detail || _t("El cobro fue rechazado o cancelado."));
                return false;
            }
        }
        line.setPaymentStatus("retry");
        this._showError(_t("El cobro sigue pendiente. Verifica la terminal antes de volver a intentar."));
        return false;
    }

    async sendPaymentCancel(order, uuid) {
        const orderId = this.orderIds.get(uuid);
        try {
            await this.pos.data.call(
                "pos.payment.method",
                "mercado_pago_smart_cancel_order",
                [[this.payment_method_id.id], orderId || false]
            );
            this.orderIds.delete(uuid);
            return true;
        } catch (error) {
            this._showError(this._errorMessage(error), _t("No se pudo cancelar el cobro"));
            return false;
        }
    }
}

export class MercadoPagoTapPayment extends MercadoPagoPayment {
    async sendPaymentRequest(uuid) {
        const line = this._line(uuid);
        const instructions = this.payment_method_id.mercado_pago_tap_instructions ||
            _t("Realiza el cobro en Point Tap desde la aplicación de Mercado Pago.");
        const confirmed = await ask(this.env.services.dialog, {
            title: _t("Cobrar con Mercado Pago Point Tap"),
            body: `${instructions}\n\n${_t("Importe")}: ${this.env.utils.formatCurrency(line.amount)}`,
            confirmLabel: _t("Ya realicé el cobro"),
            cancelLabel: _t("Cancelar"),
        }, {}, ConfirmationDialog);
        if (!confirmed) {
            line.setPaymentStatus("retry");
            return false;
        }
        const reference = await makeAwaitable(this.env.services.dialog, TextInputPopup, {
            title: _t("Referencia de Point Tap"),
            placeholder: _t("Escribe la referencia aprobada de Mercado Pago"),
        });
        if (!reference?.trim()) {
            line.setPaymentStatus("retry");
            return false;
        }
        line.transaction_id = reference.trim();
        line.setReceiptInfo(
            `${_t("Mercado Pago Point Tap")}\n${_t("Referencia")}: ${line.transaction_id}`
        );
        line.setPaymentStatus("done");
        return true;
    }

    async sendPaymentCancel() {
        return true;
    }
}

register_payment_method("mercado_pago_smart", MercadoPagoSmartPayment);
register_payment_method("mercado_pago_tap", MercadoPagoTapPayment);

patch(ReceiptScreen.prototype, {
    setup() {
        super.setup(...arguments);
        onMounted(() => this._sendMercadoPagoReceipt());
    },

    async _sendMercadoPagoReceipt() {
        const order = this.currentOrder;
        if (order.xasMercadoPagoReceiptSent) {
            return;
        }
        const mercadoPagoLine = order.payment_ids.find((line) =>
            ["mercado_pago_smart", "mercado_pago_tap"].includes(
                line.payment_method_id.use_payment_terminal
            )
        );
        if (!mercadoPagoLine) {
            return;
        }
        const partner = order.getPartner();
        const email = partner?.invoice_emails || partner?.email ||
            mercadoPagoLine.payment_method_id.mercado_pago_receipt_email;
        if (!email) {
            this.notification.add(
                _t("No se envió el ticket: el cliente y el método de pago no tienen correo."),
                { type: "warning" }
            );
            return;
        }
        try {
            order.xasMercadoPagoReceiptSent = true;
            for (let attempt = 0; attempt < 10 && !order.isSynced; attempt++) {
                await wait(500);
            }
            if (!order.isSynced) {
                throw new Error(_t("La venta todavía no se ha sincronizado con el servidor."));
            }
            const fullTicketImage = await this.generateTicketImage();
            const basicTicketImage = this.pos.config.basic_receipt
                ? await this.generateTicketImage(true)
                : null;
            await this.pos.data.call("pos.order", "action_send_receipt", [
                [order.id],
                email,
                fullTicketImage,
                basicTicketImage,
            ]);
            this.notification.add(_t("Ticket enviado a %s", email), { type: "success" });
        } catch (error) {
            order.xasMercadoPagoReceiptSent = false;
            const message = error?.data?.message || error?.message || String(error);
            this.notification.add(
                _t("No se pudo enviar el ticket: %s", message),
                { type: "danger" }
            );
        }
    },
});
