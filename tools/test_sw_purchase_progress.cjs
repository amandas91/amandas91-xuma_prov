const fs = require('fs'), vm = require('vm'), assert = require('assert');
const source=fs.readFileSync(require('path').join(__dirname, '../xas_sw_cfdi_client/static/src/js/purchase_progress.js'),'utf8');
let service, tick, notices=[], calls=0, failure=false;
vm.runInNewContext(source.slice(0,source.indexOf('class LiveBalance')).replace(/^import .*;$/mg,''),{
 window:{addEventListener:()=>{}},registry:{category:()=>({add:(name,s)=>service=s})},reactive:x=>x,
 setInterval:(fn,ms)=>{assert.equal(ms,60000);tick=fn},Set,Date,
});
let balance=9;
const instance=service.start({}, {orm:{call:async()=>{calls++;if(failure)throw Error();return {balance,reserved:0,consumed:1,delivery_pending:0,payment_pending:false,environment:'test'}}},notification:{add:(...args)=>notices.push(args)}});
(async()=>{
 await instance.watch(1);assert.equal(instance.entries[1].balance,9);assert.equal(notices.length,0);
 balance=19;tick();await new Promise(r=>setImmediate(r));assert.equal(instance.entries[1].balance,19);assert.equal(notices.length,1);
 tick();await new Promise(r=>setImmediate(r));assert.equal(notices.length,1);
 failure=true;tick();await new Promise(r=>setImmediate(r));assert(instance.entries[1].error);assert.equal(instance.entries[1].balance,19);
 failure=false;tick();await new Promise(r=>setImmediate(r));assert(!instance.entries[1].error);
 console.log('BACKGROUND_POLL_60S_BALANCE_NOTIFICATION_NO_DUPLICATE_ERROR_RECOVERY_OK');
})().catch(e=>{console.error(e);process.exitCode=1});
