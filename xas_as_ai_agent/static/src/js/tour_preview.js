/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { patch } from '@web/core/utils/patch';
import { useService } from '@web/core/utils/hooks';
import { TourStartWidget } from '@web_tour/widgets/tour_start';
import { tourService } from '@web_tour/js/tour_service';
import { tourState } from '@web_tour/js/tour_state';
import { session } from '@web/session';

const isHelp = (name) => typeof name === 'string' &&
    (name.startsWith('xas_guided_draft_') || name.startsWith('xas_help_'));

patch(TourStartWidget.prototype, {
    setup() {
        super.setup(...arguments);
        this.previewOrm = useService('orm');
        this.previewAction = useService('action');
        this.previewNotification = useService('notification');
    },
    get isHelpDraft() { return this.tourData.name?.startsWith('xas_guided_draft_'); },
    async openHelpPreview() {
        if (session.db?.startsWith('xas-tour-preview')) {
            return this.tour.startTour(this.tourData.name, {
                mode: 'manual', url: '/tu_erp', fromDB: true,
            });
        }
        try {
            const action = await this.previewOrm.call('web_tour.tour', 'action_preview_help_tour',
                [[this.props.record.resId]]);
            await this.previewAction.doAction(action);
        } catch (error) {
            this.previewNotification.add(error.data?.message || 'No pudimos abrir la base aislada de pruebas.',
                {type: 'warning'});
        }
    },
    _onStartTour() {
        if (this.isHelpDraft) { return this.openHelpPreview(); }
        return super._onStartTour(...arguments);
    },
    _onTestTour() {
        if (this.isHelpDraft) { return this.openHelpPreview(); }
        return super._onTestTour(...arguments);
    },
});

// Ni el botón nativo ni reanudar una sesión antigua pueden ejecutar ayuda en modo automático.
patch(tourService, {
    async start(env, dependencies) {
        if (session.xas_help_preview || session.xas_help_recording || session.xas_help_validation) { tourState.clear(); }
        const current = tourState.getCurrentTour();
        if (isHelp(current)) {
            const config = tourState.getCurrentConfig();
            if (config) { tourState.setCurrentConfig({...config, mode: 'manual'}); }
        }
        const service = await super.start(env, dependencies);
        const start = service.startTour;
        service.startTour = (name, options = {}) => {
            if (isHelp(name)) { env.services?.xas_guided_help?.beforeStart(name); }
            return start(name, isHelp(name) ? {...options, mode: 'manual'} : options);
        };
        return service;
    },
});
