/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { patch } from '@web/core/utils/patch';
import { TourInteractive } from '@web_tour/js/tour_interactive/tour_interactive';

patch(TourInteractive.prototype, {
    start(env, pointer, onTourEnd) {
        const help = this.name?.startsWith('xas_guided_draft_') || this.name?.startsWith('xas_help_');
        this.xasGuide = help ? env.services.xas_guided_help : null;
        const result = super.start(env, pointer, () => {
            this.xasGuide?.completed();
            onTourEnd();
        });
        this.xasGuide?.attach(this, pointer);
        return result;
    },
    findTriggers(anchor) {
        if (!this.xasGuide) { return super.findTriggers(anchor); }
        try { return super.findTriggers(anchor); } catch { return []; }
    },
    play() {
        const result = super.play(...arguments);
        this.xasGuide?.sync(this);
        return result;
    },
});
