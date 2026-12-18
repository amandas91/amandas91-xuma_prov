// Regresión del resultado del botón: asignación correcta sin aviso falso de error.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const path = new URL('../xas_tu_erp_administrator/static/src/js/support_channel_message.js', import.meta.url);
const source = fs.readFileSync(path, 'utf8').replace(/^import .*;$/gm, '');
let extension;
const html = '<div>Responsable: Administrator</div>';
const context = {
    Message: {prototype: {}},
    patch: (_target, value) => { extension = value; },
    markup: value => ({safeHtml: value}),
};
vm.runInNewContext(source, context);
const notifications = [];
let inserted;
const component = {
    xasSupportNotice: {id: 35, available: true},
    xasSupportTaking: {busy: false},
    message: {id: 100},
    store: {'mail.message': {insert: value => { inserted = value; }}},
    xasSupportOrm: {call: async () => ({body: html})},
    xasSupportNotification: {add: (message, options) => notifications.push({message, type: options.type})},
};
await extension.xasTakeSupport.call(component);
assert.equal(inserted.id, 100);
assert.equal(inserted.body.safeHtml, html);
assert.equal(notifications.length, 1);
assert.equal(notifications[0].type, 'success');
assert.equal(component.xasSupportTaking.busy, false);
component.xasSupportOrm.call = async () => { throw {data: {message: 'Ya fue asignado a otro técnico.'}}; };
await extension.xasTakeSupport.call(component);
assert.equal(notifications[1].type, 'warning');
assert.equal(notifications[1].message, 'Ya fue asignado a otro técnico.');
assert.equal(component.xasSupportTaking.busy, false);
console.log('NATIVE_MESSAGE_STORE_HTML_SUCCESS_AND_REAL_RPC_ERROR_OK');
