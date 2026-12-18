// Regresión: fallo real, reintento, limpieza del error y derivación a ayuda.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source = fs.readFileSync(new URL('../xas_tu_erp_base/static/src/js/support_chatbot.js', import.meta.url), 'utf8')
    .replace(/^import .*;$/gm, '').replace('export class', 'class');
const context = {Component: class {}, registry: {category: () => ({add: () => {}})}};
vm.runInNewContext(source + '\nthis.Chat = TuErpSupportChatbot;', context);
const chat = new context.Chat();
chat.state = {subject: '¿Cómo crear un producto?', aiBusy: false, aiError: '', aiSources: [], aiTours: []};
chat.orm = {call: async () => { throw {data: {message: 'La consulta supera el tamaño admitido.'}}; }};
await chat.askAgent();
assert.equal(chat.state.aiBusy, false);
assert.match(chat.state.aiError, /tamaño/);
assert.equal(chat.state.aiAnswer, '');
chat.orm.call = async () => ({answer: 'Respuesta aprobada', sources: [], tours: []});
await chat.askAgent();
assert.equal(chat.state.aiError, '');
assert.equal(chat.state.aiAnswer, 'Respuesta aprobada');
chat.agentNotResolved();
assert.equal(chat.state.step, 'escalate');
const xml = fs.readFileSync(new URL('../xas_tu_erp_base/static/src/xml/support_chatbot.xml', import.meta.url), 'utf8');
assert.ok(xml.includes('!state.aiBusy &amp;&amp; !state.aiError &amp;&amp; state.aiAnswer'));
assert.ok(xml.includes('t-on-click="askAgent"'));
assert.ok(xml.includes('Solicitar ayuda'));
console.log('SUPPORT_AI_ERROR_RETRY_AND_SUCCESS_FEEDBACK_OK');
