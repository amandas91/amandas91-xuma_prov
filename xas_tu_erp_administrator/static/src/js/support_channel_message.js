/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { Message } from '@mail/core/common/message';
import { patch } from '@web/core/utils/patch';
import { useService } from '@web/core/utils/hooks';
import { markup, useState } from '@odoo/owl';

patch(Message.prototype, {
    setup() {
        super.setup(...arguments);
        this.xasSupportOrm = useService('orm');
        this.xasSupportNotification = useService('notification');
        this.xasSupportTaking = useState({busy: false});
    },
    get xasSupportNotice() {
        const document = new DOMParser().parseFromString(String(this.message.richBody || this.message.body || ''), 'text/html');
        const notice = document.querySelector('.xas_support_notice');
        const link = notice?.querySelector('a[data-oe-model="xas.tuerp.support.request"]');
        const id = Number(link?.getAttribute('data-oe-id'));
        return id > 0 ? {id, available: notice.classList.contains('xas_support_available')} : null;
    },
    async xasTakeSupport() {
        const notice = this.xasSupportNotice;
        if (!notice?.available || this.xasSupportTaking.busy) { return; }
        this.xasSupportTaking.busy = true;
        try {
            const result = await this.xasSupportOrm.call('xas.tuerp.support.request', 'take_support_from_channel', [[notice.id]]);
            if (result.body) { this.store['mail.message'].insert({id: this.message.id, body: markup(result.body)}); }
            this.xasSupportNotification.add('El soporte quedó asignado a ti.', {type: 'success'});
        } catch (error) {
            this.xasSupportNotification.add(error.data?.message || 'No se pudo tomar el soporte. Puede estar asignado a otro técnico.', {type: 'warning'});
        } finally { this.xasSupportTaking.busy = false; }
    },
});
