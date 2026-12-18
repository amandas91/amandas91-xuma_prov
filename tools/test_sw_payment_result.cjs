const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const source=fs.readFileSync(path.join(__dirname,'../xas_sw_cfdi/static/src/payment/result.js'),'utf8');
async function run(state, reference='TUERP-SW-'+'x'.repeat(32)) {
 const nodes=Object.fromEntries(['title','detail','spinner','return','celebration','timer-bar','countdown','seconds'].map(k=>[k,{hidden:['return','celebration','timer-bar','countdown'].includes(k),textContent:''}]));
 const timers=[],messages=[];let closed=false,calls=0;
 vm.runInNewContext(source,{URLSearchParams,location:{search:'?reference='+reference+'&collection_status=approved'},document:{getElementById:k=>nodes[k]},fetch:async()=>{calls++;return {ok:true,json:async()=>({state,client_origin:'https://don-gio.analyticaspace.online',return_url:'https://don-gio.analyticaspace.online/tu_erp/customer-invoices'})}},window:{opener:{postMessage:(...a)=>messages.push(a)},close:()=>closed=true},setTimeout:(fn,ms)=>timers.push([fn,ms])});
 await new Promise(r=>setImmediate(r));
 return {nodes,timers,messages,calls,close(){for(let i=0;i<5;i++){assert(!closed);const next=timers.shift();assert.equal(next[1],1000);next[0]();if(i<4)assert.equal(nodes.seconds.textContent,4-i)}return closed}};
}
(async()=>{
 for(const state of ['pending','delivery']){const r=await run(state);assert(!r.nodes.spinner.hidden);assert.equal(r.messages.length,0);assert.equal(r.timers[0][1],5000)}
 const done=await run('done');assert(done.nodes.spinner.hidden);assert(!done.nodes['timer-bar'].hidden);assert(!done.nodes.celebration.hidden);assert.equal(done.messages[0][1],'https://don-gio.analyticaspace.online');assert(done.close());
 const review=await run('review');assert(review.nodes.spinner.hidden);assert.equal(review.messages.length,0);
 const invalid=await run('done','1');assert.equal(invalid.calls,0);assert.equal(invalid.messages.length,0);
 console.log('PAYMENT_PAGE_PENDING_DELIVERY_CONFIRMED_CLOSE_REVIEW_INVALID_OK');
})().catch(e=>{console.error(e);process.exitCode=1});
