const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../xas_app_credits/static/src/js/payment_result.js'), 'utf8');
async function scenario(state, fail = false) {
    let now = 0, closed = 0, requested;
    const tasks = [], listeners = {}, nodes = {};
    for (const id of ['payment-title','payment-detail','payment-status','payment-countdown','payment-help','payment-close']) {
        nodes[id] = { textContent:'', hidden:true, addEventListener(type, fn) { this[type] = fn; } };
    }
    class Clock extends Date { static now() { return now; } }
    const context = { URL, Date:Clock, document:{getElementById:id=>nodes[id]},
        window:{location:{href:'https://central.example/tu-erp/credits/result?reference=secret&status=approved&payment_id=123',origin:'https://central.example'},close(){closed++;},addEventListener(type,fn){listeners[type]=fn;}},
        setTimeout(fn, delay){ tasks.push({fn,delay}); return tasks.length; }, clearTimeout(){},
        fetch:async (url,options)=>{requested={url:String(url),options};if(fail)throw Error('offline');return {ok:true,json:async()=>({state})};} };
    vm.runInNewContext(source,context);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(requested.url,'https://central.example/tu-erp/credits/status?reference=secret');
    assert.equal(requested.options.cache,'no-store');
    return {nodes,tasks,listeners,closed:()=>closed,advance(ms){now+=ms;const task=tasks.shift();if(task)task.fn();}};
}
(async()=>{
    const approved=await scenario('credited');
    assert.equal(approved.nodes['payment-countdown'].textContent,'5');
    assert.equal(approved.closed(),0);
    approved.advance(4999);assert.equal(approved.closed(),0);
    approved.advance(1);assert.equal(approved.closed(),1);
    assert.match(approved.nodes['payment-help'].textContent,/manualmente/);
    for(const state of ['pending','review','unknown']){
        const run=await scenario(state);
        assert.equal(run.closed(),0);assert.equal(run.nodes['payment-countdown'].hidden,true);
        if(state==='pending')assert.equal(run.tasks[0].delay,3000);
        else assert.equal(run.tasks.length,0);
    }
    const offline=await scenario('pending',true);assert.equal(offline.tasks[0].delay,3000);
    const aborted=await scenario('credited');aborted.listeners.pagehide();aborted.advance(6000);assert.equal(aborted.closed(),0);
    const controllerSource = fs.readFileSync(path.join(__dirname, '../xas_app_credits/static/src/js/client_controller.js'), 'utf8')
        .replace(/^import .*;$/gm, '').replace('export class CreditClientController', 'class CreditClientController');
    const ctx = {FormController:class {},formView:{},registry:{category:()=>({add(){}})}};
    vm.runInNewContext(controllerSource+';this.TestController=CreditClientController;',ctx);
    const controller=new ctx.TestController();
    let dirty=false,loads=0,calls=0;
    controller.model={root:{resId:42,isDirty:async()=>dirty,load:async()=>{loads++;}}};
    controller.creditOrm={call:async()=>{calls++;return {changed:true};}};
    await controller.syncCredits();assert.equal(loads,1);
    dirty=true;await controller.syncCredits();assert.equal(calls,1);
    dirty=false;controller.creditStopped=true;await controller.syncCredits();assert.equal(calls,1);
    controller.creditStopped=false;controller.creditOrm.call=async()=>{throw Error('offline');};
    await controller.syncCredits();assert.equal(controller.creditSyncing,false);
    console.log('PAYMENT_RETURN_PENDING_APPROVED_COUNTDOWN_FALLBACK_NETWORK_AND_CLEANUP_OK');
})().catch(error=>{console.error(error);process.exitCode=1;});
