/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { TourRecorder } from '@web_tour/js/tour_recorder/tour_recorder';
import { browser } from '@web/core/browser/browser';
import { useService } from '@web/core/utils/hooks';
import { captureHelpControl } from './visual_tour_capture';

export class HelpVisualRecorder extends TourRecorder {
    static template = 'xas_as_ai_agent.HelpVisualRecorder';
    static props = {...TourRecorder.props, recording: Object};
    setup() {
        super.setup();
        this.action = useService('action');
        this.storageKey = `xas_visual_recording_${this.props.recording.id}_${this.props.recording.nonce}`;
        let saved = {};
        try { saved = JSON.parse(browser.localStorage.getItem(this.storageKey) || '{}'); } catch { /* Recuperación vacía. */ }
        Object.assign(this.state, {steps: Array.isArray(saved.steps) ? saved.steps : [],
            tourName: saved.title || this.props.recording.title || '', recording: false,
            editedElement: undefined, collapsed: false, busy: false, error: '', saved: false});
    }
    // El grabador nativo maneja la captura de eventos; no usamos su captura de
    // teclado porque ésta almacena valores y comandos automáticos.
    recordKeyboardEvent() {}
    recordConfirmationKeyboardEvent() {}
    recordClickEvent(event) {
        if (!this.state.recording || event.target.closest('.o_tour_recorder')) { return; }
        const controller = this.action.currentController;
        const model = controller?.action?.res_model || controller?.props?.resModel;
        const step = captureHelpControl(event.target, model);
        if (!step) { return; }
        if (this.state.steps.at(-1)?.trigger === step.trigger) { return; }
        if (this.state.steps.length >= (this.props.recording.single_step ? 1 : 15)) {
            this.state.error = 'El recorrido admite hasta 15 pasos. Pausa la grabación y revisa la lista.';
            this.state.recording = false;
            return;
        }
        this.state.steps.push(step);
        if (this.props.recording.single_step) { this.state.recording = false; }
        this.state.saved = false;
        this.persist();
    }
    persist() {
        this.state.saved = false;
        browser.localStorage.setItem(this.storageKey, JSON.stringify({title: this.state.tourName, steps: this.state.steps}));
    }
    toggleRecording() { this.state.recording = !this.state.recording; this.state.error = ''; }
    removeStep(index) { this.state.steps.splice(index, 1); this.state.saved = false; this.persist(); }
    async saveTour() {
        this.state.recording = false;
        this.state.busy = true;
        this.state.error = '';
        try {
            await this.orm.call('web_tour.tour', 'action_save_visual_recording',
                [[this.props.recording.id], this.state.tourName, this.state.steps.map(step => ({
                    trigger: step.trigger, content: step.content, run: step.run,
                    tooltip_position: step.tooltip_position, xas_target_model: step.xas_target_model || false})),
                    this.props.recording.nonce]);
            this.persist();
            this.state.saved = true;
        } catch (error) {
            this.state.error = error.data?.message || 'No se pudo guardar. Revisa los pasos e inténtalo otra vez.';
        } finally { this.state.busy = false; }
    }
}
