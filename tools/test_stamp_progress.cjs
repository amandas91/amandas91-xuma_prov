const fs = require('fs');
const assert = require('assert/strict');
const source = fs.readFileSync(__dirname + '/../xas_sw_cfdi_client/static/src/js/stamp_progress.js', 'utf8')
    .replace(/^import .*;\n/gm, '').replace('export function ', 'function ');
class Bus {
    handlers = new Map();
    addEventListener(name, callback) { this.handlers.set(name, callback); }
    trigger(name, detail) { this.handlers.get(name)?.({ detail }); }
}
const entries = new Map();
const registry = { category: name => ({ add: (key, value) => entries.set(key, value) }) };
class FormController {}
const rpcBus = new Bus();
new Function('Component', 'onMounted', 'onWillUnmount', 'useState', 'xml', 'registry', 'rpcBus', 'patch', 'useBus', 'useService', 'FormController', source)(
    class {}, () => {}, () => {}, x => x, x => x, registry, rpcBus,
    (target, methods) => Object.assign(target, methods), () => {}, () => {}, FormController);
const env = { bus: { trigger: () => events++ } };
let events = 0;
const progress = entries.get('xas_cfdi_progress').start(env);
const request = (id, model='xas.app.credit.confirm', method='action_confirm') => ({ data: { id, params: { model, method } } });
rpcBus.trigger('RPC:REQUEST', request(1));
assert.equal(progress.state.active, true);
progress.update('Reserva registrada'); assert.equal(progress.state.message, 'Reserva registrada');
rpcBus.trigger('RPC:REQUEST', request(2));
rpcBus.trigger('RPC:RESPONSE', { ...request(1), error: new Error('rechazo') });
assert.equal(progress.state.active, true);
rpcBus.trigger('RPC:RESPONSE', request(2)); assert.equal(progress.state.active, false); assert.equal(events,2);
rpcBus.trigger('RPC:REQUEST', request(3, 'account.move', 'write')); assert.equal(progress.state.active,false);
(async () => {
    let loads=0, reads=0, dirty=false, revision='1:sending', fail=false;
    const controller = { model: { root: { resModel:'account.move', resId:11, fields:{ xas_sw_demo_mode:{} }, isDirty:async()=>dirty, load:async()=>loads++ } },
        xasStampProgress:progress, xasStampOrm:{ call:async()=> { reads++; if(fail)throw Error('read failed'); return {revision,message:'Reserva registrada'}; } } };
    const sync = (force=false) => FormController.prototype.xasSyncStamp.call(controller, force);
    await sync(); assert.equal(loads,1);
    await sync(); assert.equal(loads,1);
    revision='1:done'; await sync(); assert.equal(loads,2);
    dirty=true; await sync(true); assert.equal(loads,2); assert.equal(reads,3);
    dirty=false; fail=true; await sync(); assert.equal(controller.xasStampSyncing,false);
    fail=false; await sync(true); assert.equal(loads,3);
    controller.xasStampStopped=true; await sync(true); assert.equal(loads,3);
    console.log('STAMP_PROGRESS_BUSY_ERRORS_MULTI_REQUESTS_REFRESH_AND_DIRTY_EDIT_PROTECTION_OK');
})().catch(e=>{ console.error(e);process.exitCode=1; });
