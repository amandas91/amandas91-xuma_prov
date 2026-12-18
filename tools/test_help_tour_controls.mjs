// Coder: Giovany Villarreal (giv@analytica.space)
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const services = new Map();
const registry = {category: name => ({add: (key, value) => {if (name === 'services') services.set(key, value);}})};
const timers = new Map();
const session = {db: 'xas-tour-preview', xas_help_preview: 'xas_guided_draft_36'};
const browser = {setInterval: callback => {const id = Symbol(); timers.set(id, callback); return id;},
    clearInterval: id => timers.delete(id), location: {href: 'https://xas-tour-preview.example/tu_erp?xas_preview_tour=xas_guided_draft_36'},
    history: {state: {}, replaceState() {}}};
let cleared = 0;
let calls = [];
const bus = new EventTarget();
const env = {bus};
const target = {classList: {add() {}, remove() {}}};
let service;
let now = 0, missingVisible = false, activeEngine;
const steps = [
    {trigger: '.modern_sidebar_item[data-menu="point_of_sale.menu_point_root"]', content: 'Abre Punto de venta', run: 'click'},
    {trigger: '.missing', content: 'Espera el menú', run: 'edit'},
    {trigger: '.exists', content: 'Paso visible', run: 'edit'},
];
const makeEngine = () => ({name: session.xas_help_preview, steps, currentActionIndex: 0,
    actions: steps.map(step => ({step, anchor: step.trigger, event: step.run, pointerInfo: {content: step.content}})),
    observer: {disconnect() {}}, removeListeners() {},
    get currentAction() { return this.actions[this.currentActionIndex]; },
    findTriggers(selector) { return selector !== '.missing' || missingVisible ? [target] : []; },
    play() {if (this.currentActionIndex >= this.actions.length) service.completed(); else service.sync(this);}});
const native = {async startTour(name, options) {calls.push({name, options}); activeEngine = makeEngine(); service.attach(activeEngine, {stop() {}});}};
const source = readFileSync(new URL('../xas_as_ai_agent/static/src/js/help_tour_controls.js', import.meta.url), 'utf8')
    .replace(/^import .*;\s*$/gm, '').replace(/^export /gm, '');
vm.runInNewContext(source, {Component: class {}, reactive: value => value, useState: value => value,
    browser, registry, useService() {}, session, URL, Date: {now: () => now},
    rpc: async () => true, tourState: {clear: () => {cleared++;}}});
service = services.get('xas_guided_help').start(env, {tour_service: native, notification: {}});
bus.dispatchEvent(new Event('WEB_CLIENT_READY'));
await Promise.resolve();
assert.equal(calls.length, 1);
assert.equal(calls[0].options.mode, 'manual');
assert.equal(calls[0].options.redirect, false);
assert.equal(service.state.total, 3);
assert.equal(service.state.requiresAction, true);
assert.equal(service.state.canAdvance, false);
service.move(1);
assert.equal(service.state.index, 0, 'Siguiente no debe saltarse abrir la aplicación');
// El motor nativo avanza sólo tras el clic real del usuario.
activeEngine.currentActionIndex++;
activeEngine.play();
assert.equal(service.state.index, 1);
assert.equal(service.state.waiting, true);
assert.equal(service.state.missing, false, 'No mostrar error mientras carga la pantalla');
service.move(1);
assert.equal(service.state.index, 1, 'No saltar controles que no están visibles');
now = 6000;
activeEngine.isBusy = true;
service.sync(activeEngine);
assert.equal(service.state.waiting, true, 'Esperar mientras el gestor de acciones está ocupado');
activeEngine.isBusy = false;
service.sync(activeEngine);
assert.equal(service.state.missing, true);
assert.equal(service.state.selector, '.missing');
service.move(-1);
assert.equal(service.state.index, 0);
assert.equal(service.state.missing, false);
activeEngine.currentActionIndex++;
activeEngine.play();
missingVisible = true;
service.sync(activeEngine);
assert.equal(service.state.canAdvance, true, 'Permitir revisar un campo visible sin escribir datos');
service.move(1);
assert.equal(service.state.index, 2);
service.move(1);
assert.equal(service.state.finished, true);
await service.restart();
assert.equal(service.state.finished, false);
service.stop();
assert.equal(service.state.active, false);
assert.equal(timers.size, 0);
assert.equal(cleared, 1);
service.attach(makeEngine(), {stop() {}});
assert.equal(service.state.active, false, 'Cerrar durante la carga no debe reabrir la barra');
const template = readFileSync(new URL('../xas_as_ai_agent/static/src/xml/help_tour_controls.xml', import.meta.url), 'utf8');
assert.match(template, /<button t-if="!state.requiresAction and !state.loading and !state.finished"/,
    'Siguiente debe ocultarse cuando se necesita una interacción real');
assert.doesNotMatch(template, /Siguiente no omite/);
console.log('HELP_TOUR_REQUIRES_REAL_NAVIGATION_WAITS_FOR_LOAD_AND_CLEANUP_OK');
