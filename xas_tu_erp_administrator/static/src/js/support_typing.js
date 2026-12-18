/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { Composer } from '@mail/core/common/composer';
import { patch } from '@web/core/utils/patch';
import { useService } from '@web/core/utils/hooks';
import { onWillUnmount } from '@odoo/owl';
import { browser } from '@web/core/browser/browser';

patch(Composer.prototype, {
    setup() {
        super.setup(...arguments);
        this.xasTypingOrm = useService('orm');
        onWillUnmount(() => this.xasStopTyping());
    },
    onInput(event) {
        super.onInput(...arguments);
        if (this.thread?.model !== 'xas.tuerp.support.request' || this.props.type !== 'message') { return; }
        const id = this.thread.id;
        const active = Boolean(event?.target?.textContent?.trim() || this.props.composer.composerText?.trim());
        if (!active) { this.xasStopTyping(); return; }
        if (this.xasTypingId && this.xasTypingId !== id) { this.xasStopTyping(); }
        this.xasTypingId = id;
        browser.clearTimeout(this.xasTypingTimeout);
        this.xasTypingTimeout = browser.setTimeout(() => this.xasStopTyping(), 4000);
        if (Date.now() - (this.xasLastTyping || 0) >= 3000) {
            this.xasLastTyping = Date.now();
            this.xasTypingOrm.call('xas.tuerp.support.request', 'set_customer_typing', [[id], true]).catch(() => {});
        }
    },
    xasStopTyping() {
        browser.clearTimeout(this.xasTypingTimeout);
        const id = this.xasTypingId;
        this.xasTypingId = null;
        this.xasLastTyping = 0;
        if (id) { this.xasTypingOrm.call('xas.tuerp.support.request', 'set_customer_typing', [[id], false]).catch(() => {}); }
    },
    async sendMessage() {
        try { return await super.sendMessage(...arguments); }
        finally { this.xasStopTyping(); }
    },
});
