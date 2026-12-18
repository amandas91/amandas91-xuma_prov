// Coder: Giovany Villarreal (giv@analytica.space)
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const source = readFileSync(new URL('../xas_as_ai_agent/static/src/js/visual_tour_capture.js', import.meta.url), 'utf8').replace('export function', 'function');
const scope = {};
vm.runInNewContext(source + ';this.capture=captureHelpControl;', scope);
const element = (selector, attrs, text='') => ({textContent:text, getAttribute:name => attrs[name],
    closest:query => query===selector ? element(selector,attrs,text) : null,
    get value() { throw new Error('No debe capturar valores'); }});
const sidebar=scope.capture(element('.modern_sidebar_item[data-menu]', {'data-menu':'stock.menu_stock_root'}, 'Inventario'), null);
assert.equal(sidebar.trigger, '.modern_sidebar_item[data-menu="stock.menu_stock_root"]');
const field=scope.capture(element('.o_form_view .o_field_widget[name]', {name:'name'}), 'product.template');
assert.equal(field.run, 'edit'); assert.equal(field.xas_target_model,'product.template');
assert.equal(field.trigger,'.o_form_view .o_field_widget[name="name"]');
assert.equal(scope.capture(element('.o_form_view .o_field_widget[name]', {name:'name'}), null),null);
assert.equal(scope.capture(element('.o_form_button_save',{}),'product.template'),null);
assert.equal(scope.capture(element('.o_list_button_add',{}),null).trigger,'.o_list_button_add, .o-kanban-button-new');
assert.equal(scope.capture(element('.o-kanban-button-new',{}),null).trigger,'.o_list_button_add, .o-kanban-button-new');
assert.equal(scope.capture(element('[data-menu-xmlid]', {'data-menu-xmlid':'bad\"]'}),null),null);
const recorder=readFileSync(new URL('../xas_as_ai_agent/static/src/js/visual_tour_recorder.js',import.meta.url),'utf8');
assert.match(recorder,/recordKeyboardEvent\(\) \{\}/);
assert.match(recorder,/recordConfirmationKeyboardEvent\(\) \{\}/);
console.log('VISUAL_RECORDER_SAFE_CONTROLS_NO_FORM_VALUES_OK');
