// Coder: Giovany Villarreal (giv@analytica.space)
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
let nativeTests = 0;
const runs = [];
class TourStartWidget {
    setup() {}
    get tourData() { return this.props.record.data; }
    _onStartTour() { nativeTests++; }
    _onTestTour() { nativeTests++; }
}
const patch = (target, extension) => {
    const parent = Object.create(Object.getPrototypeOf(target), Object.getOwnPropertyDescriptors(target));
    Object.setPrototypeOf(extension, parent);
    Object.defineProperties(target, Object.getOwnPropertyDescriptors(extension));
};
const tourService = {async start() { return {startTour: (name, options) => runs.push({name, options})}; }};
let savedConfig = {mode: 'auto', fromDB: true};
const tourState = {getCurrentTour: () => 'xas_guided_draft_36',
    getCurrentConfig: () => savedConfig, setCurrentConfig: value => {savedConfig = value;}};
const session = {db: 'ADMIN_TU_ERP'};
const source = readFileSync(new URL('../xas_as_ai_agent/static/src/js/tour_preview.js', import.meta.url), 'utf8')
    .replace(/^import .*;\s*$/gm, '');
vm.runInNewContext(source, {patch, TourStartWidget, tourService, tourState, session, useService: () => ({})});
const service = await tourService.start({}, {});
assert.equal(savedConfig.mode, 'manual');
service.startTour('xas_guided_draft_36', {mode: 'auto'});
service.startTour('xas_help_36_hash', {mode: 'auto'});
service.startTour('other_native_tour', {mode: 'auto'});
assert.equal(runs[0].options.mode, 'manual');
assert.equal(runs[1].options.mode, 'manual');
assert.equal(runs[2].options.mode, 'auto');
const widget = new TourStartWidget();
widget.props = {record: {resId: 36, data: {name: 'xas_guided_draft_36'}}};
let previews = 0;
widget.openHelpPreview = async () => { previews++; };
await widget._onStartTour();
await widget._onTestTour();
assert.equal(previews, 2);
assert.equal(nativeTests, 0);
widget.props.record.data.name = 'other_native_tour';
widget._onTestTour();
assert.equal(nativeTests, 1);
console.log('HELP_TOUR_MANUAL_ONLY_AND_PREVIEW_BUTTONS_OK');
