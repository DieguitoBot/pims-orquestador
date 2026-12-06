/** Browser regression checks using the existing Chromium DevTools Protocol.
 * Node >=22 (native WebSocket); no npm dependencies. Loopback preview only.
 * Start scripts/previsualizar_panel.py and a temporary headless Chromium profile.
 * All synthetic data stays in the test page and is visibly marked as a fixture.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {spawnSync} from 'node:child_process';

const baseline = process.argv.includes('--baseline');
const label = baseline ? 'before' : 'after';
const origin = baseline ? 'http://127.0.0.1:9018' : 'http://127.0.0.1:9019';
const output = process.env.PIMS_UI_OUTPUT || '/tmp/pims-ui-evidence';
await fs.mkdir(output, {recursive: true});
const tab = await (await fetch('http://127.0.0.1:' + (process.env.PIMS_UI_DEBUG_PORT || '9229') + '/json/new?about:blank', {method: 'PUT'})).json();
const ws = new WebSocket(tab.webSocketDebuggerUrl);
await new Promise(resolve => ws.addEventListener('open', resolve, {once: true}));
let serial = 0;
const pending = new Map();
const errors = [];
let recording = null;
const call = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++serial;
  pending.set(id, {resolve, reject, method});
  ws.send(JSON.stringify({id, method, params}));
});
ws.addEventListener('message', event => {
  const message = JSON.parse(event.data);
  if (message.id) {
    const entry = pending.get(message.id);
    pending.delete(message.id);
    message.error ? entry.reject(Error(entry.method + ': ' + JSON.stringify(message.error))) : entry.resolve(message.result);
  } else if (message.method === 'Runtime.exceptionThrown') {
    errors.push(message.params.exceptionDetails);
  } else if (message.method === 'Page.screencastFrame') {
    const frame = message.params;
    call('Page.screencastFrameAck', {sessionId: frame.sessionId}).catch(() => {});
    if (recording) recording.push({data: frame.data, time: frame.metadata.timestamp});
  }
});
const evaluate = async expression => {
  const result = await call('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
  if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
};
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function waitFor(expression) {
  for (let attempt = 0; attempt < 100; attempt++) {
    if (await evaluate(expression)) return;
    await pause(100);
  }
  throw Error('Timed out: ' + expression);
}
async function screenshot(name) {
  const result = await call('Page.captureScreenshot', {format: 'png', captureBeyondViewport: false});
  await fs.writeFile(path.join(output, name + '.png'), Buffer.from(result.data, 'base64'));
}
async function finishVideo(name) {
  const frames = recording;
  recording = null;
  if (!frames.length) return null;
  const directory = path.join(output, name + '-frames');
  await fs.mkdir(directory, {recursive: true});
  let list = '';
  for (const [index, frame] of frames.entries()) {
    const file = path.join(directory, String(index).padStart(5, '0') + '.jpg');
    await fs.writeFile(file, Buffer.from(frame.data, 'base64'));
    list += `file '${file}'\nduration ${Math.max(.04, (frames[index + 1]?.time ?? frame.time + 1) - frame.time)}\n`;
  }
  const manifest = path.join(directory, 'frames.txt');
  await fs.writeFile(manifest, list);
  const result = spawnSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', manifest,
    '-vf', 'scale=ceil(iw/2)*2:ceil(ih/2)*2', '-pix_fmt', 'yuv420p', path.join(output, name + '.mp4')]);
  return result.status === 0 ? name + '.mp4' : 'Video unavailable: ' + String(result.stderr || result.error);
}
const checks = [];
function check(name, condition) {
  assert.ok(condition, name);
  checks.push(name);
}
try {
  await call('Page.enable'); await call('Runtime.enable'); await call('Network.enable');
  await call('Network.setCacheDisabled', {cacheDisabled: true});
  await call('Network.emulateNetworkConditions', {offline: false, latency: 150, downloadThroughput: 200000, uploadThroughput: 90000});
  await call('Page.addScriptToEvaluateOnNewDocument', {source: `window.shifts=[];new PerformanceObserver(list=>window.shifts.push(...list.getEntries().map(entry=>({value:entry.value,input:entry.hadRecentInput})))).observe({type:'layout-shift',buffered:true})`});
  const results = [];
  for (const width of baseline ? [1440, 390] : [1440, 1024, 768, 390, 320]) {
    await call('Emulation.setDeviceMetricsOverride', {width, height: 1000, deviceScaleFactor: 1, mobile: false});
    await call('Emulation.setCPUThrottlingRate', {rate: width <= 390 ? 4 : 1});
    await call('Page.navigate', {url: 'about:blank'});
    await pause(100);
    if ([1440, 390].includes(width)) {
      recording = [];
    }
    await call('Page.navigate', {url: origin + '/?review=' + width + '#' + 'panel'});
    await waitFor(`location.origin === '${origin}' && !!document.body`);
    // Timed snapshots also capture frames in headless environments where the
    // screencast stream stops painting after navigation. About 5 fps, not a
    // frame-performance recording; useful for inspecting loading shifts.
    if (recording) {
      for (let frame = 0; frame < 16; frame++) {
        const shot = await call('Page.captureScreenshot', {format: 'jpeg', quality: 75});
        recording.push({data: shot.data, time: Date.now() / 1000});
        await pause(200);
      }
    }
    await waitFor(`document.querySelectorAll('.agent-card').length === 8`);
    await pause(2000);
    if (recording) {
      const shot = await call('Page.captureScreenshot', {format: 'jpeg', quality: 75});
      recording.push({data: shot.data, time: Date.now() / 1000});
    }
    const stats = await evaluate(`({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,cards:document.querySelectorAll('.agent-card').length,cls:window.shifts.filter(e=>!e.input).reduce((sum,e)=>sum+e.value,0)})`);
    if (recording) stats.video = await finishVideo(label + '-panel-' + width);
    if (!baseline) check('8 agents and no page overflow at ' + width, stats.cards === 8 && stats.scrollWidth <= width);
    for (const view of ['panel', 'evaluar', 'flujos', 'integracion', 'historial']) {
      await evaluate(`activate('${view}',false);window.scrollTo(0,0)`);
      await pause(500);
      await screenshot(`${label}-${view}-${width}`);
      if (!baseline) check('no overflow: ' + view + ' at ' + width, await evaluate('document.documentElement.scrollWidth <= innerWidth'));
    }
    results.push(stats);
  }
  if (!baseline) {
    await call('Network.emulateNetworkConditions', {offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1});
    await call('Emulation.setCPUThrottlingRate', {rate: 1});
    await evaluate(`activate('panel',false);$('nav-toggle').click()`);
    check('mobile navigation expands', await evaluate(`$('nav-toggle').getAttribute('aria-expanded') === 'true'`));
    await call('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27});
    await call('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27});
    check('Escape closes menu and restores focus', await evaluate(`$('nav-toggle').getAttribute('aria-expanded') === 'false' && document.activeElement === $('nav-toggle')`));
    await call('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9});
    await call('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9});
    check('keyboard focus has visible outline', await evaluate(`getComputedStyle(document.activeElement).outlineStyle !== 'none'`));
    await evaluate(`document.querySelector('.agent-card .card-bottom button:last-child').click()`);
    check('agent modal labelled with heading', await evaluate(`$('agent-dialog').open && $('agent-detail-title').textContent.length > 0`));
    await call('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27});
    await call('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27});
    await waitFor(`!$('agent-dialog').open`);
    check('Escape closes modal', await evaluate(`!$('agent-dialog').open`));
    await evaluate(`choose('incidentes');$('description').value='';$('request-form').requestSubmit()`);
    check('required error is associated with field', await evaluate(`$('description').getAttribute('aria-invalid') === 'true' && $('description-error').textContent.length > 0`));
    await evaluate(`$('example').click()`);
    check('example clears error and updates count', await evaluate(`!$('description').hasAttribute('aria-invalid') && $('description-count').textContent.startsWith(String($('description').value.length))`));
    // Browser-only stub: preserve fetch payloads, never call an agent from UI tests.
    await evaluate(`window.uiRequests=[];window.originalFetch=window.fetch;window.fetch=async (url, options={})=>{
      if(options.method==='POST') {
        window.uiRequests.push({url,options}); return new Response(JSON.stringify({detail:'fixture'}),{status:429,headers:{'Retry-After':'2','Content-Type':'application/json'}});
      }
      return window.originalFetch(url,options);
    };$('request-form').requestSubmit()`);
    await waitFor(`!state.busy && window.uiRequests.length === 1`);
    check('429 is explained and POST is not retried', await evaluate(`$('execution-status').textContent.includes('2 s') && window.uiRequests.length === 1 && !$('execute').disabled`));
    check('incident payload and idempotency preserved', await evaluate(`JSON.parse(window.uiRequests[0].options.body).entrada.descripcion_evento === $('description').value && window.uiRequests[0].options.headers['Idempotency-Key'].length === 32`));
    await screenshot('after-error-429-320');
    for (const operation of ['riesgos', 'dsar', 'flujo', 'objetivo']) {
      const count = await evaluate('window.uiRequests.length');
      await evaluate(`choose('${operation}');$('example').click();$('request-form').requestSubmit()`);
      await waitFor(`!state.busy && window.uiRequests.length === ${count + 1}`);
      const request = await evaluate(`({url:window.uiRequests.at(-1).url,body:JSON.parse(window.uiRequests.at(-1).options.body)})`);
      const correct = operation === 'riesgos' ? request.body.entrada.probabilidad === 4 && request.body.entrada.impacto === 4
        : operation === 'dsar' ? request.body.entrada.scope === 'normativa' && typeof request.body.entrada.case === 'string'
        : operation === 'flujo' ? request.url === '/api/flujos/incidente-riesgo' && request.body.probabilidad === 4
        : request.url === '/api/ejecuciones' && request.body.proveedor_id === null && request.body.probabilidad === 4;
      check('frontend contract preserved: ' + operation, correct);
    }
    await evaluate(`window.fetch=window.originalFetch`);
    // History fixtures are injected at the data boundary, visibly identified.
    await evaluate(`window.historyFixtures=[
      {solicitud_id:'11111111-1111-4111-8111-111111111111',operation:'agent:riesgos',status:'completed',actualizado:1796599200},
      {solicitud_id:'22222222-2222-4222-8222-222222222222',operation:'flow:Análisis de privacidad y transferencias internacionales de proveedores universitarios',status:'running',actualizado:1796599200},
      {solicitud_id:'33333333-3333-4333-8333-333333333333',operation:'agent:incidentes',status:'waiting_for_agent',actualizado:null},
      {solicitud_id:'44444444-4444-4444-8444-444444444444',operation:'agent:dsar',status:'failed',actualizado:1796599200}
    ];window.fixtureMode=mode=>{state.history=mode==='empty'?[]:mode==='one'?window.historyFixtures.slice(0,1):mode==='many'?Array.from({length:20},(_,i)=>({...window.historyFixtures[i%4],solicitud_id:'fixture-'+i})):window.historyFixtures;renderHistory()};
    const controls=document.createElement('div');controls.id='fixture-controls';controls.style='position:fixed;bottom:8px;left:8px;z-index:20;background:#fff;padding:8px;border:1px solid #777;font:12px system-ui;max-width:calc(100vw - 16px)';controls.textContent='Prueba local · datos ficticios ';for(const mode of ['worst','empty','one','many']){const button=document.createElement('button');button.textContent=mode;button.onclick=()=>window.fixtureMode(mode);controls.append(button)}document.body.append(controls);
    activate('historial',false);window.fixtureMode('worst');window.scrollTo(0,0)`);
    check('history has 4 rows, textual states and missing-date fallback', await evaluate(`document.querySelectorAll('#history-list tbody tr').length === 4 && $('history-list').textContent.includes('Sin fecha') && $('history-list').textContent.includes('Pendiente de agente')`));
    await screenshot('after-history-fixtures-320');
    check('worst case no overflow', await evaluate('document.documentElement.scrollWidth <= innerWidth'));
    await evaluate(`$('history-status').value='failed';$('history-status').dispatchEvent(new Event('change'))`);
    check('history filter works', await evaluate(`document.querySelectorAll('#history-list tbody tr').length === 1 && $('history-list').textContent.includes('Con errores')`));
    await evaluate(`$('history-status').value='all';window.fixtureMode('worst');[...document.querySelectorAll('#history-list button')].find(b=>b.textContent==='Detener espera local').click()`);
    check('cancel requires explicit confirmation', await evaluate(`$('cancel-dialog').open`));
    await evaluate(`document.querySelector('#cancel-dialog button[value=back]').click()`);
    await waitFor(`!$('cancel-dialog').open`);
    check('cancel dismissed without request', await evaluate(`!$('cancel-dialog').open`));
    for (const mode of ['empty', 'one', 'many']) {
      await evaluate(`window.fixtureMode('${mode}')`);
      check('history ' + mode + ' renders without overflow', await evaluate('document.documentElement.scrollWidth <= innerWidth'));
    }
    await evaluate(`window.fixtureMode('worst')`);
    await call('Emulation.setDeviceMetricsOverride', {width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false});
    await evaluate('window.scrollTo(0,0)');
    await screenshot('after-history-fixtures-1440');
    // Zoom-equivalent large text; no hardcoded text heights may clip content.
    await call('Emulation.setDeviceMetricsOverride', {width: 720, height: 1000, deviceScaleFactor: 1, mobile: false});
    await evaluate(`document.documentElement.style.fontSize='200%'`);
    check('large text history has no page overflow', await evaluate('document.documentElement.scrollWidth <= innerWidth'));
    await evaluate(`$('history-list').scrollIntoView({block:'start'})`);
    await screenshot('after-history-large-text');
    await evaluate(`document.documentElement.style.fontSize='';$('fixture-controls').remove();window.resultFixture={estado:'parcial',status:'partially_completed',solicitud_id:'fixture-only',request_id:'fixture-request',execution_id:'fixture-execution',correlation_id:'fixture-correlation',operation:'incidente_proveedor',actualizado:1796599200,pasos:[{agente:'incidentes',estado:'error',error:'Servicio no disponible en esta prueba ficticia.'}],warnings:['Fixture local de revisión visual.']};window.fetch=async (url,options={})=>String(url).startsWith('/api/ejecuciones/')&&!options.method?new Response(JSON.stringify(window.resultFixture),{status:200,headers:{'Content-Type':'application/json'}}):window.originalFetch(url,options);window.fixtureMode('worst');document.querySelector('#history-list button').click()`);
    await waitFor(`!$('result-panel').hidden && $('raw-result').textContent.includes('fixture-correlation')`);
    check('opening history clears previous request messages', await evaluate(`$('execution-status').hidden && $('live-progress').hidden`));
    await evaluate('window.fetch=window.originalFetch');
    check('result retains errors, ids and JSON', await evaluate(`$('raw-result').textContent.includes('fixture-correlation') && $('result-content').textContent.includes('Servicio no disponible') && $('result-content').textContent.includes('fixture-request')`));
    const downloadPath = path.join(output, 'downloads-' + Date.now());
    await fs.mkdir(downloadPath, {recursive: true});
    await call('Browser.setDownloadBehavior', {behavior: 'allow', downloadPath});
    await evaluate(`$('download-result').click()`);
    let downloaded;
    for (let attempt = 0; attempt < 100; attempt++) {
      try { downloaded = JSON.parse(await fs.readFile(path.join(downloadPath, 'pims-resultado.json'), 'utf8')); break; }
      catch { await pause(100); }
    }
    check('JSON download preserves trace identifiers', downloaded?.correlation_id === 'fixture-correlation');
    await evaluate(`$('result-panel').scrollIntoView()`);
    await screenshot('after-result-fixture');
    await call('Emulation.setEmulatedMedia', {features: [{name:'prefers-reduced-motion',value:'reduce'}]});
    check('reduced motion applied', await evaluate(`matchMedia('(prefers-reduced-motion: reduce)').matches && getComputedStyle($('execute')).transitionDuration === '0s'`));
    await call('Accessibility.enable');
    const tree = await call('Accessibility.getFullAXTree');
    check('accessibility tree contains labelled form', tree.nodes.some(node => node.role?.value === 'textbox' && node.name?.value.includes('Escenario')));
  }
  check('no uncaught JavaScript errors', errors.length === 0);
  await fs.writeFile(path.join(output, label + '.json'), JSON.stringify({results, checks, errors}, null, 2));
  console.log(JSON.stringify({label, results, checks: checks.length, errors}, null, 2));
} finally {
  ws.close();
}
