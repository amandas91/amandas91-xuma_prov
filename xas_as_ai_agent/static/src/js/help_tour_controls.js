/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { Component, reactive, useState } from '@odoo/owl';
import { browser } from '@web/core/browser/browser';
import { registry } from '@web/core/registry';
import { useService } from '@web/core/utils/hooks';
import { rpc } from '@web/core/network/rpc';
import { session } from '@web/session';
import { tourState } from '@web_tour/js/tour_state';

export const helpTourService = {
    dependencies: ['tour_service', 'notification'],
    start(env, {tour_service: native, notification}) {
        const state = reactive({active: false, name: '', loading: false, finished: false,
            index: 0, total: 0, content: '', selector: '', missing: false, waiting: false,
            requiresAction: false, canAdvance: false, ambiguous: false, error: '',
            draftReview: Boolean(session.db?.startsWith('xas-tour-preview') &&
                typeof session.xas_help_preview === 'string' && session.xas_help_preview.startsWith('xas_guided_draft_review_')),
            reviewer: Boolean(session.xas_help_preview) || session.db?.startsWith('xas-tour-preview')});
        let engine, pointer, clock, highlight, observedAction, actionSince = 0;
        let booted = false, cancelled = false;
        const clearHighlight = () => { highlight?.classList.remove('xas_help_target'); highlight = null; };
        const clean = () => {
            browser.clearInterval(clock);
            engine?.observer?.disconnect();
            engine?.removeListeners?.();
            pointer?.stop?.();
            clearHighlight();
            engine = pointer = null;
            observedAction = null;
        };
        const api = {
            state,
            beforeStart(name) {
                clean();
                cancelled = false;
                Object.assign(state, {active: true, name, loading: true, finished: false,
                    index: 0, total: 0, content: 'Preparando tu recorrido…', selector: '',
                    missing: false, waiting: true, requiresAction: false, canAdvance: false, error: ''});
            },
            attach(instance, nativePointer) {
                if (cancelled) {
                    instance.observer?.disconnect();
                    instance.removeListeners?.();
                    nativePointer?.stop?.();
                    return;
                }
                engine = instance;
                pointer = nativePointer;
                state.active = true;
                state.name = instance.name;
                state.loading = false;
                state.total = instance.steps.length;
                api.sync(instance);
                browser.clearInterval(clock);
                clock = browser.setInterval(() => api.sync(instance), 500);
            },
            sync(instance) {
                if (!state.active || state.finished || instance !== engine) { return; }
                const action = instance.currentAction;
                if (!action) { return; }
                if (observedAction !== action) {
                    observedAction = action;
                    actionSince = Date.now();
                }
                state.index = Math.max(0, instance.steps.indexOf(action.step));
                state.content = action.pointerInfo?.content || action.step.content || 'Realiza el paso indicado.';
                state.selector = action.anchor || action.step.trigger;
                let target, matches = [];
                try { matches = instance.findTriggers(state.selector); } catch { matches = []; }
                state.ambiguous = state.draftReview && matches.length > 1;
                target = state.ambiguous ? null : matches[0];
                // La navegación la realiza el usuario; Siguiente no debe saltarse sus menús.
                state.requiresAction = action.event === 'click' &&
                    /\[data-menu(?:-xmlid)?=|\.o_list_button_add\b|\.o-kanban-button-new\b/.test(state.selector);
                state.waiting = Boolean(instance.isBusy) || (!target && Date.now() - actionSince < 5000);
                state.missing = !target && !state.waiting;
                state.canAdvance = Boolean(target) && !state.waiting && !state.requiresAction;
                if (highlight !== target) {
                    clearHighlight();
                    highlight = target;
                    target?.classList.add('xas_help_target');
                }
            },
            async start(name) {
                api.beforeStart(name);
                try {
                    await native.startTour(name, {mode: 'manual', fromDB: true, redirect: false});
                } catch {
                    state.loading = false;
                    state.error = 'No pudimos cargar el recorrido. Reintenta o regresa a administración para revisarlo.';
                }
            },
            move(delta, reviewSkip = false) {
                if (!engine || state.finished) { return; }
                api.sync(engine);
                if (delta > 0 && !state.canAdvance && !(reviewSkip && state.draftReview)) { return; }
                // Cambia sólo la instrucción; nunca ejecuta el run del paso.
                const next = Math.max(0, engine.currentActionIndex + delta);
                engine.currentActionIndex = Math.min(next, engine.actions.length);
                engine.play();
                api.sync(engine);
            },
            completed() {
                browser.clearInterval(clock);
                clearHighlight();
                Object.assign(state, {loading: false, finished: true, missing: false,
                    waiting: false, requiresAction: false, canAdvance: false,
                    content: 'Terminaste de revisar los pasos del recorrido.'});
            },
            restart() { return api.start(state.name); },
            stop() {
                cancelled = true;
                clean();
                tourState.clear();
                state.active = false;
                rpc('/tu-erp/tour-preview/finish', {}).catch(() => {});
                const url = new URL(browser.location.href);
                url.searchParams.delete('xas_preview_tour');
                url.searchParams.delete('tour');
                browser.history.replaceState(browser.history.state, '', url.href);
            },
        };
        env.bus.addEventListener('WEB_CLIENT_READY', () => {
            if (!booted && session.xas_help_preview) {
                booted = true;
                api.start(session.xas_help_preview);
            }
        });
        return api;
    },
};
registry.category('services').add('xas_guided_help', helpTourService);

export class HelpTourControls extends Component {
    static template = 'xas_as_ai_agent.HelpTourControls';
    static props = {};
    setup() {
        this.guide = useService('xas_guided_help');
        this.state = useState(this.guide.state);
    }
}
registry.category('main_components').add('xas_as_ai_agent.HelpTourControls', {Component: HelpTourControls});
