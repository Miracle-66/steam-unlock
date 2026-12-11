'use strict';
/* 直接验证 file:// 单文件预览。只启动独立的无头 Edge，不操作桌面或 Steam。 */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {pathToFileURL} = require('node:url');
const root = path.resolve(__dirname, '..');
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'su-preview-check-'));
const edge = process.env.EDGE_BINARY || [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
].find((file) => fs.existsSync(file));
if (!edge) throw new Error('Edge not found; set EDGE_BINARY to a Chromium executable.');
const browser = spawn(edge, ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=0', '--user-data-dir=' + profile, pathToFileURL(path.join(root, 'preview.html')).href], {stdio: 'ignore'});
const pending = new Map(), errors = [], network = [];
let socket, sequence = 0, checks = 0;
function check(name, ok) { if (!ok) throw new Error('FAIL: ' + name); checks++; console.log('PASS ' + name); }
function send(method, params = {}, timeout = 15000) {
  return new Promise((resolve, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => { pending.delete(id); reject(new Error('CDP timeout: ' + method)); }, timeout);
    pending.set(id, {resolve, reject, timer});
    socket.send(JSON.stringify({id, method, params}));
  });
}
async function evaluate(expression) {
  const result = await send('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}
async function wait(expression) {
  for (let i = 0; i < 80; i++) { if (await evaluate(expression)) return; await delay(125); }
  throw new Error('UI timeout: ' + expression);
}
async function shot(name) {
  try {
    const result = await send('Page.captureScreenshot', {format: 'png'}, 12000);
    fs.writeFileSync(path.join(__dirname, 'review-' + name + '.png'), Buffer.from(result.data, 'base64'));
  } catch (error) {
    console.log('SKIP screenshot ' + name + '：无头截图超时');
  }
}
async function main() {
  let port;
  for (let i = 0; i < 100; i++) {
    const file = path.join(profile, 'DevToolsActivePort');
    if (fs.existsSync(file)) { port = fs.readFileSync(file, 'utf8').split('\n')[0]; break; }
    await delay(100);
  }
  if (!port) throw new Error('Edge debugging port did not start.');
  const targets = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
  const target = targets.find((t) => t.type === 'page' && t.url.includes('preview.html'));
  if (!target) throw new Error('Preview page not found.');
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, {once: true}); socket.addEventListener('error', reject, {once: true}); });
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) {
      const task = pending.get(message.id); pending.delete(message.id); clearTimeout(task.timer);
      if (message.error) task.reject(new Error(JSON.stringify(message.error))); else task.resolve(message.result);
    }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params);
    if (message.method === 'Network.requestWillBeSent') network.push(message.params.request.url);
  });
  await send('Runtime.enable'); await send('Page.enable'); await send('Network.enable');
  await send('Emulation.setDeviceMetricsOverride', {width: 1440, height: 960, deviceScaleFactor: 1, mobile: false});
  await send('Page.reload');
  await wait("document.getElementById('envSummary')?.textContent.includes('payload')");
  check('offline preview and four pages', await evaluate("window.SU_PREVIEW && !document.getElementById('previewBanner').hidden && document.querySelectorAll('#nav [data-page]').length === 4"));
  await shot('home');
  await evaluate("document.getElementById('appInput').value='Hades II'; document.getElementById('btnGo').click()");
  await wait("document.querySelectorAll('.game-choice').length === 1 && !document.getElementById('btnConfirmGo').hidden");
  check('name search and game preview', await evaluate("document.getElementById('selectedGame').textContent.includes('1145350')"));
  await evaluate("document.getElementById('btnConfirmGo').click()");
  await wait("document.getElementById('bJob').textContent === '准备完成'");
  check('successful preparation', await evaluate("document.getElementById('result').textContent.includes('等待 Steam') && document.getElementById('btnRetry').hidden"));
  await evaluate("document.getElementById('previewOutcome').value='partial'; document.getElementById('btnConfirmGo').click()");
  await wait("document.getElementById('bJob').textContent === '部分成功'");
  check('partial result and retry', await evaluate("!document.getElementById('btnRetry').hidden && document.getElementById('result').classList.contains('warn')"));
  await shot('partial');
  await evaluate("document.getElementById('previewOutcome').value='done'; document.getElementById('btnRetry').click()");
  await wait("document.getElementById('bJob').textContent === '准备完成'");
  check('retry succeeds', await evaluate("document.getElementById('btnRetry').hidden"));
  await evaluate("document.getElementById('previewOutcome').value='error'; document.getElementById('btnConfirmGo').click()");
  await wait("document.getElementById('bJob').textContent === '失败'");
  check('failed result is visible', await evaluate("document.getElementById('result').textContent.includes('模拟网络失败')"));
  await evaluate("document.querySelector('[data-page=lib]').click()");
  await wait("document.querySelectorAll('#libList .row').length === 3 && document.querySelector('#segFilter [data-filter=todo]').textContent.endsWith(' 1')");
  check('cleaned cache is not a false alert', await evaluate("document.querySelector('#segFilter [data-filter=todo]').textContent.endsWith(' 1') && document.querySelector('#segFilter [data-filter=installed]').textContent.endsWith(' 2')"));
  await shot('library');
  await evaluate("document.querySelector('[data-filter=todo]').click()");
  check('attention filter', await evaluate("document.querySelectorAll('#libList .row').length === 1"));
  await evaluate("document.querySelector('#libList [data-act=remove]').click()");
  await wait("document.getElementById('modal').classList.contains('is-open')");
  await evaluate("document.getElementById('modalCancel').click()");
  check('remove can be cancelled', await evaluate("document.querySelectorAll('#libList .row').length === 1 && !document.getElementById('modal').classList.contains('is-open')"));
  await evaluate("document.querySelector('[data-page=dl]').click(); document.getElementById('trInput').value='Hades II'; document.getElementById('btnTrSearch').click()");
  await wait("document.querySelector('#trResults [data-act=detail]') !== null");
  await evaluate("document.querySelector('#trResults [data-act=detail]').click()");
  await wait("document.querySelector('#trFiles [data-act=get]') !== null");
  check('tools and trainer detail', await evaluate("!document.getElementById('page-dl').hidden && document.getElementById('btnClient').disabled"));
  await evaluate("document.querySelector('[data-page=settings]').click()");
  check('missing payload explained in settings', await evaluate("!document.getElementById('page-settings').hidden && document.getElementById('btnKernel').disabled && document.getElementById('btnKernelText').textContent.includes('payload')"));

  await evaluate("document.querySelector('[data-page=lib]').click()");
  await wait("document.querySelectorAll('#libList .row').length === 1");
  check('library starts with card view', await evaluate("document.getElementById('libList').classList.contains('is-grid')"));
  await evaluate("document.querySelector('#segView [data-view=list]').click()");
  check('list view switch works', await evaluate("!document.getElementById('libList').classList.contains('is-grid')"));
  await evaluate("document.querySelector('#libList [data-act=detail]').click()");
  check('detail explains state and next step', await evaluate("!document.getElementById('drawer').hidden && document.getElementById('detailBody').textContent.includes('Hades II') && document.getElementById('detailBody').textContent.includes('重试准备') && document.getElementById('app').inert && document.activeElement.id === 'btnCloseDrawer'"));
  await shot('detail');
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  const drawerClosed = await evaluate("({hidden: document.getElementById('drawer').hidden, inert: document.getElementById('app').inert, focus:document.activeElement.dataset.act, element:document.activeElement.tagName})");
  if (!(drawerClosed.hidden && !drawerClosed.inert && drawerClosed.focus === 'detail')) console.log('Drawer focus:', JSON.stringify(drawerClosed));
  check('drawer closes and returns keyboard focus', drawerClosed.hidden && !drawerClosed.inert && drawerClosed.focus === 'detail');
  await evaluate("document.querySelector('#libList [data-act=remove]').click()");
  await wait("!document.getElementById('modal').hidden");
  check('destructive confirmation focuses cancel', await evaluate("document.activeElement.id === 'modalCancel' && document.getElementById('app').inert"));
  await evaluate("document.getElementById('modalOk').focus(); document.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',bubbles:true,cancelable:true}))");
  check('confirmation traps keyboard focus', await evaluate("document.activeElement.id === 'modalCancel'"));
  await evaluate("document.getElementById('modalCancel').click(); document.getElementById('btnHelp').click()");
  check('guide describes offline mode and shortcuts', await evaluate("document.getElementById('modalInfo').textContent.includes('Ctrl + K') && document.getElementById('modalInfo').textContent.includes('离线预览')"));
  await evaluate("document.getElementById('modalOk').click(); document.querySelector('[data-page=settings]').click(); document.querySelector('#segTheme [data-theme=dark]').click(); document.getElementById('tgMotion').click()");
  check('dark theme and motion preference apply', await evaluate("document.documentElement.dataset.theme === 'dark' && document.documentElement.dataset.motion === 'reduce'"));
  await delay(350); await shot('dark-settings');
  await send('Page.reload');
  await wait("document.getElementById('envSummary')?.textContent.includes('payload')");
  check('theme and view preferences survive reload', await evaluate("document.documentElement.dataset.theme === 'dark' && document.documentElement.dataset.motion === 'reduce' && !document.getElementById('libList').classList.contains('is-grid')"));
  await evaluate("document.getElementById('btnTheme').click(); document.querySelector('[data-page=settings]').click(); document.getElementById('tgMotion').click(); document.querySelector('#segTheme [data-theme=light]').click(); document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true,cancelable:true}))");
  check('Ctrl K opens home search', await evaluate("!document.getElementById('page-home').hidden && document.activeElement.id === 'appInput'"));
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'2',altKey:true,bubbles:true,cancelable:true}))");
  check('Alt 2 switches to library', await evaluate("!document.getElementById('page-lib').hidden && document.getElementById('tab-lib').getAttribute('aria-selected') === 'true'"));
  await wait("document.querySelectorAll('#libList .row').length === 3");
  await evaluate("document.getElementById('searchInput').value='nothing matches'; document.getElementById('searchInput').dispatchEvent(new Event('input',{bubbles:true}))");
  check('filtered empty state offers recovery', await evaluate("!document.getElementById('libEmpty').hidden && document.getElementById('btnLibraryEmpty').textContent === '清除筛选'"));
  await evaluate("document.getElementById('btnLibraryEmpty').click()");
  check('clear filters restores collection', await evaluate("document.querySelectorAll('#libList .row').length === 3 && document.getElementById('searchInput').value === ''"));
  await evaluate("window.originalRequest = window.suPreview.request; window.suPreview.request = async (path,body) => { if(path === '/api/list') throw new Error('Test connection failure'); return window.originalRequest(path,body); }; document.getElementById('btnReload').click()");
  await wait("document.getElementById('libSummary').textContent.includes('读取失败')");
  check('library error preserves existing collection', await evaluate("document.querySelectorAll('#libList .row').length === 3"));
  await evaluate("window.suPreview.request = window.originalRequest; document.getElementById('btnReload').click()");
  await wait("!document.getElementById('libSummary').textContent.includes('读取失败')");
  await evaluate("document.querySelector('[data-page=home]').click(); document.getElementById('appInput').value='Hades II'; document.getElementById('btnGo').click()");
  await wait("!document.getElementById('btnConfirmGo').hidden");
  await evaluate("window.unlockCount=0; window.suPreview.request = async (path,body) => { if(path === '/api/unlock') window.unlockCount++; return window.originalRequest(path,body); }; document.getElementById('previewOutcome').value='error'; document.getElementById('btnConfirmGo').click(); document.getElementById('btnConfirmGo').click()");
  await wait("document.getElementById('bJob').textContent === '进行中'");
  await evaluate("document.getElementById('appInput').value='Hollow Knight'; document.getElementById('appInput').dispatchEvent(new Event('input',{bubbles:true})); document.getElementById('btnGo').click()");
  await wait("document.getElementById('selectedGame').textContent.includes('367520') && !document.getElementById('selectedGame').hidden");
  await wait("document.getElementById('bJob').textContent === '失败'");
  check('double click submits only once', await evaluate("window.unlockCount === 1"));
  check('changing search preserves active task identity', await evaluate("document.querySelector('#recentActions .recent-action b').textContent === 'Hades II'"));
  await evaluate("document.getElementById('previewOutcome').value='done'; document.getElementById('btnRetry').click()");
  await wait("document.getElementById('bJob').textContent === '准备完成'");
  check('retry targets original game after search changes', await evaluate("document.querySelector('#recentActions .recent-action b').textContent === 'Hades II'"));
  await evaluate("window.suPreview.request = async (path,body) => { if(path === '/api/unlock') throw new Error('Test submission failure'); return window.originalRequest(path,body); }; document.getElementById('btnConfirmGo').click()");
  await wait("document.getElementById('bJob').textContent === '失败'");
  check('submission errors expose retry and release controls', await evaluate("!document.getElementById('btnRetry').hidden && !document.getElementById('btnConfirmGo').disabled && document.getElementById('result').textContent.includes('Test submission failure')"));
  await evaluate("window.suPreview.request=window.originalRequest; document.getElementById('btnRetry').click()");
  await wait("document.getElementById('bJob').textContent === '准备完成'");
  check('retry recovers from submission error', await evaluate("document.querySelector('#recentActions .recent-action b').textContent.includes('Hollow Knight')"));
  await evaluate("document.querySelector('[data-page=dl]').click(); document.getElementById('trInput').value='Hades II'; document.getElementById('btnTrSearch').click()");
  await wait("document.querySelector('#trResults [data-act=detail]') !== null");
  await evaluate("document.querySelector('#trResults [data-act=detail]').click()");
  await wait("document.querySelector('#trFiles [data-act=get]') !== null");
  await evaluate("document.querySelector('#trFiles [data-act=get]').click()");
  await wait("document.getElementById('bTrainer').textContent === '完成' && document.querySelector('#trDone [data-act=open]') !== null");
  check('trainer download reaches completed collection', await evaluate("document.querySelectorAll('#trDone .trow').length === 1"));
  await evaluate("document.getElementById('tgWatch').click(); document.getElementById('btnRefresh').click()");
  await wait("document.getElementById('tgWatch').getAttribute('aria-checked') === 'true'");
  await delay(500);
  check('watch preference survives refresh', await evaluate("document.getElementById('tgWatch').getAttribute('aria-checked') === 'true'"));
  await evaluate("if(document.getElementById('logdock').classList.contains('is-open')) document.getElementById('btnExpand').click()");
  await delay(350); await shot('tools');
  await evaluate("document.querySelector('[data-page=lib]').click(); document.querySelector('#segView [data-view=grid]').click(); document.querySelector('#segFilter [data-filter=all]').click()");
  await wait("document.querySelectorAll('#libList .row').length === 3");
  await shot('collection');
  await evaluate("document.getElementById('btnTheme').click()");
  await delay(350); await shot('dark-library');
  await evaluate("document.getElementById('btnTheme').click()");
  await delay(350);
  check('hero and bookmark removed; logs belong to tools', await evaluate("!document.querySelector('.hero') && !document.getElementById('bm') && document.getElementById('page-dl').contains(document.getElementById('logdock'))"));
  await evaluate("document.querySelector('[data-page=lib]').click(); document.querySelector('#segFilter [data-filter=all]').click()");
  await wait("document.querySelectorAll('#libList .row').length === 3");
  await evaluate("document.querySelector('#libList [data-select-game=\"1145350\"]').click()");
  check('library selection is usable', await evaluate("workspace.selected.has('1145350') && !document.getElementById('btnSelectionExport').disabled && document.getElementById('selectionCount').textContent.includes('1')"));
  const exported = await evaluate("api('/api/package/export',{appids:['1145350']})");
  check('export produces a real ZIP signature', exported.filename.endsWith('.zip') && Buffer.from(exported.data, 'base64').readUInt32LE(0) === 0x04034b50);
  await evaluate("window.beforeImportState=JSON.stringify(state.rows.find(r=>r.appid==='1145350')); document.querySelector('#libList [data-appid=\"1145350\"] [data-act=repair]').click()");
  check('card repair sets a target and opens import', await evaluate("workspace.target === '1145350' && !document.getElementById('tool-packages').hidden && document.getElementById('packageTarget').textContent.includes('1145350')"));
  await evaluate("choosePackage(new File(['addappid(413150)\\n'],'my-game.lua'),'1145350')");
  check('wrong-game Lua is rejected without changing library', await evaluate("document.getElementById('packageStatus').textContent.includes('当前选择') && !workspace.plan && state.rows.length === 3"));
  await evaluate("choosePackage(new File(['addappid(1145350)\\n--setManifestid(1145351, \"8888888888888\")\\n'],'Hades.lua'),'1145350')");
  check('standalone Lua auto-identifies and warns about missing manifest', await evaluate("workspace.plan.games[0].appid === '1145350' && workspace.plan.missing.length === 1 && document.getElementById('packagePreview').textContent.includes('还缺少')"));
  await evaluate("const dt=new DataTransfer(); dt.items.add(new File([Uint8Array.from(atob('UEsDBBQAAAAIAKxMil1ZIzZWQQAAAJUAAAAUAAAAbmVzdGVkL2NvbW11bml0eS5sdWFLTElJLCjITNEwNDQxNTY10ORKRBUx1FEAIqVECoGSJpeubnFqiW9iXmZaanEJsvlKhkbGJqZm5haWBoZGRkCVAFBLAwQUAAAACACsTIpdXNz3Lw8AAAANAAAAJQAAAG5lc3RlZC8xMTQ1MzUxXzEyMzQ1Njc4OTAxMjIubWFuaWZlc3RzcfX1V/B19PN0cw0OAQBQSwMEFAAAAAgArEyKXbcrV1EGAAAABAAAAAoAAABSRUFETUUudHh0S8lPLgYAUEsBAhQDFAAAAAgArEyKXVkjNlZBAAAAlQAAABQAAAAAAAAAAAAAAIABAAAAAG5lc3RlZC9jb21tdW5pdHkubHVhUEsBAhQDFAAAAAgArEyKXVzc9y8PAAAADQAAACUAAAAAAAAAAAAAAIABcwAAAG5lc3RlZC8xMTQ1MzUxXzEyMzQ1Njc4OTAxMjIubWFuaWZlc3RQSwECFAMUAAAACACsTIpdtytXUQYAAAAEAAAACgAAAAAAAAAAAAAAgAHFAAAAUkVBRE1FLnR4dFBLBQYAAAAAAwADAM0AAADzAAAAAAA='), c=>c.charCodeAt(0))],'community.zip')); document.querySelector('#libList [data-appid=\\\"1145350\\\"]').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}))");
  await wait("workspace.plan && !workspace.busy && workspace.plan.games[0].source_file === 'community.lua'");
  check('dropping a ZIP on a card targets that game', await evaluate("workspace.target === '1145350' && !document.getElementById('tool-packages').hidden"));
  check('compressed ZIP finds nested Lua and ignores README', await evaluate("workspace.plan.games[0].appid === '1145350' && workspace.plan.ignored === 1 && workspace.plan.missing.length === 0 && document.getElementById('packageReplace').checked"));
  await shot('packages');
  await evaluate("document.getElementById('btnApplyPackage').click()");
  await wait("document.getElementById('modal').classList.contains('is-open')");
  check('replacement requires a concrete confirmation', await evaluate("document.getElementById('modalText').textContent.includes('1') && document.getElementById('modalInfo').textContent.includes('备份')"));
  await evaluate("document.getElementById('modalCancel').click()");
  await wait("!workspace.busy");
  check('cancel keeps import preview and original game', await evaluate("workspace.plan && JSON.stringify(state.rows.find(r=>r.appid==='1145350')) === window.beforeImportState"));
  await evaluate("document.getElementById('btnApplyPackage').click()");
  await wait("document.getElementById('modal').classList.contains('is-open')");
  await evaluate("document.getElementById('modalOk').click()");
  await wait("!document.getElementById('btnUndoPackage').hidden && !workspace.busy");
  check('replacement changes library and exposes undo', await evaluate("!state.rows.find(r=>r.appid==='1145350').attention && state.rows.find(r=>r.appid==='1145350').status_note.includes('社区配置') && document.getElementById('packageStatus').textContent.includes('离线体验')"));
  await shot('imported');
  await evaluate("document.getElementById('btnUndoPackage').click()");
  await wait("document.getElementById('modal').classList.contains('is-open')");
  await evaluate("document.getElementById('modalOk').click()");
  await wait("document.getElementById('btnUndoPackage').hidden && !workspace.busy");
  check('undo restores original game state', await evaluate("JSON.stringify(state.rows.find(r=>r.appid==='1145350')) === window.beforeImportState && document.getElementById('packageStatus').textContent.includes('恢复')"));
  await evaluate("document.getElementById('communityAppid').value='1145350'; document.getElementById('btnCommunityPackage').click()");
  await wait("!document.getElementById('communityCandidates').hidden && !workspace.busy");
  check('candidate types and errors remain distinct', await evaluate("document.querySelectorAll('.candidate-row').length === 3 && document.getElementById('communityCandidates').textContent.includes('Lua + 清单') && document.getElementById('communityCandidates').textContent.includes('限流') && !workspace.plan"));
  await evaluate("document.querySelector('[data-candidate]').click()");
  await wait("workspace.plan && !workspace.busy");
  check('community source goes through same preview without a key', await evaluate("workspace.plan.source.includes('未联网') && document.getElementById('packagePreview').textContent.includes('替换已有配置')"));
  await evaluate("document.querySelector('#segTool [data-tool=diagnose]').click()");
  await wait("document.querySelectorAll('.diagnose-row').length > 0");
  check('diagnosis supplies actionable advice', await evaluate("document.getElementById('diagnoseResults').textContent.includes('payload') && document.querySelector('[data-diagnose-page=settings]')"));
  await shot('diagnose');
  await evaluate("log('测试错误记录','error'); log('测试成功记录','ok'); document.querySelector('#segTool [data-tool=logs]').click(); document.getElementById('logFilter').value='error'; document.getElementById('logFilter').dispatchEvent(new Event('change')); document.getElementById('logSearch').value='测试错误'; document.getElementById('logSearch').dispatchEvent(new Event('input'))");
  check('logs filter by severity and content', await evaluate("document.querySelectorAll('#logScroll .log-line:not([hidden])').length === 1 && !document.getElementById('tool-logs').hidden"));
  check('log header uses a compact flex layout', await evaluate("getComputedStyle(document.querySelector('.log-head')).display === 'flex' && document.querySelector('.log-head').getBoundingClientRect().height < 90"));
  await shot('logs');
  await evaluate("document.getElementById('logFilter').value='all'; document.getElementById('logSearch').value=''; filterLogs(); document.querySelector('[data-page=lib]').click()");
  await wait("document.querySelectorAll('#libList .row').length === 3");
  await evaluate("if(state.motion) document.getElementById('tgMotion').click(); const row=document.querySelector('#libList .row'); const r=row.getBoundingClientRect(); row.dispatchEvent(new PointerEvent('pointermove',{bubbles:true,pointerType:'mouse',clientX:r.right-5,clientY:r.top+5}))");
  check('cards respond with restrained physical tilt', await evaluate("Math.abs(parseFloat(document.querySelector('#libList .row').style.getPropertyValue('--tilt-x'))) <= .9 && document.querySelector('#libList .row').style.getPropertyValue('--tilt-y').includes('deg')"));
  await evaluate("document.getElementById('tgMotion').click()");
  await wait("getComputedStyle(document.querySelector('#libList .row')).transform === 'none'");
  check('reduced motion disables physical transforms', await evaluate("getComputedStyle(document.querySelector('#libList .row')).transform === 'none'"));
  await evaluate("document.querySelector('[data-page=home]').click(); document.getElementById('batchInput').value='413150\\nhttps://store.steampowered.com/app/367520/'; document.getElementById('btnQueueAdd').click()");
  check('batch input recognizes IDs and store links', await evaluate("workspace.queue.length === 2 && !document.getElementById('btnQueueStart').disabled"));
  await evaluate("document.getElementById('previewOutcome').value='done'; document.getElementById('btnQueueStart').click()");
  await wait("workspace.queue.every(g=>g.status==='done') && !workspace.running");
  check('queue processes games serially to completion', await evaluate("workspace.queue.every(g=>g.status==='done') && !workspace.active && !state.curJob"));
  await evaluate("workspace.queue=[]; renderQueue(); document.querySelector('#segTool [data-tool=utilities]').click()");
  for (const [width,height] of [[390,844],[520,460],[700,560],[1147,803],[1440,960],[1920,1032]]) {
    await send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: false});
    for (const page of ['home', 'lib', 'dl', 'settings']) {
      await evaluate("document.querySelector('[data-page=" + page + "]').click(); document.getElementById('main').scrollTop=0"); await delay(300);
      check('layout ' + width + 'x' + height + ': ' + page, await evaluate("document.getElementById('main').scrollWidth <= document.getElementById('main').clientWidth + 1 && document.body.scrollWidth <= innerWidth + 1 && document.getElementById('main').clientHeight > 100"));
      if (width === 520 && page === 'home') await shot('narrow');
      if (width === 390 && page === 'lib') { await evaluate("document.getElementById('main').scrollTop=220"); await delay(250); await shot('mobile-library'); }
    }
  }
  await send('Emulation.setDeviceMetricsOverride', {width:520, height:460, deviceScaleFactor:1, mobile:false});
  await evaluate("document.getElementById('btnExpand').click()");
  await delay(350);
  check('expanded logs preserve usable small window content', await evaluate("document.getElementById('main').clientHeight >= 100 && document.body.scrollWidth <= innerWidth"));
  await evaluate("document.getElementById('btnExpand').click()");
  await send('Emulation.setDeviceMetricsOverride', {width:1440, height:960, deviceScaleFactor:1, mobile:false});
  await evaluate("document.querySelector('[data-page=home]').click(); document.getElementById('appInput').value='unknown game'; document.getElementById('btnGo').click()");
  await wait("document.getElementById('gameSearchStatus').textContent.includes('没有找到')");
  check('search without results has an actionable hint', await evaluate("document.getElementById('btnConfirmGo').hidden && document.getElementById('gameSearchStatus').textContent.includes('App ID')"));
  await evaluate("document.getElementById('appInput').value=''; document.getElementById('appInput').dispatchEvent(new Event('input',{bubbles:true})); document.getElementById('main').scrollTop=0");
  await delay(350); await shot('final-home');
  await evaluate("document.querySelector('[data-page=lib]').click()");
  await wait("document.querySelectorAll('#libList .row').length === 3");
  await evaluate("const t=document.querySelector('#libList .row .row-title'); t.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:160,clientY:160}))");
  check('context menu opens anywhere on a card', await evaluate("!document.getElementById('ctxMenu').hidden && document.querySelectorAll('#ctxMenu .ctx-item').length === 5"));
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  check('Esc closes the context menu', await evaluate("document.getElementById('ctxMenu').hidden"));
  await evaluate("const t2=document.querySelector('#libList .row .row-title'); t2.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:160,clientY:160})); document.querySelector('#ctxMenu [data-ctx=lua]').click()");
  await wait("!document.getElementById('luaEditor').hidden");
  check('Lua editor opens with line numbers', await evaluate("document.getElementById('luaText').value.includes('addappid') && document.getElementById('luaGutter').childElementCount === document.getElementById('luaText').value.split('\\n').length"));
  await evaluate("document.getElementById('btnLuaMode').click()");
  check('version mode toggle comments setManifestid', await evaluate("document.getElementById('luaModeHint').textContent.includes('自动') && /^\\s*--\\s*setManifestid\\(/m.test(document.getElementById('luaText').value)"));
  await evaluate("document.getElementById('btnLuaSave').click()");
  await wait("document.getElementById('modal').classList.contains('is-open')");
  check('preview save explains restart and backup', await evaluate("document.getElementById('modalTitle').textContent.includes('重启 Steam') && document.getElementById('modalInfo').textContent.includes('.bak-') && document.getElementById('modalCancel').textContent === '稍后' && document.getElementById('luaEditor').hidden"));
  await evaluate("document.getElementById('modalCancel').click()");
  await evaluate("document.querySelector('[data-page=lib]').click()");
  await delay(250);
  const rail = "document.getElementById('app').classList.contains('is-nav-collapsed') && Math.round(document.querySelector('.sidebar').getBoundingClientRect().width) === 64";
  check('sidebar starts expanded', await evaluate("!document.getElementById('app').classList.contains('is-nav-collapsed') && Math.round(document.querySelector('.sidebar').getBoundingClientRect().width) === 212 && document.getElementById('btnNavToggle').getAttribute('aria-expanded') === 'true'"));
  await evaluate("document.getElementById('btnNavToggle').click()");
  await delay(250);
  check('toggle collapses the sidebar to an icon rail', await evaluate(rail + " && getComputedStyle(document.querySelector('#tab-lib .nav-text')).display === 'none' && document.getElementById('btnNavToggle').getAttribute('aria-expanded') === 'false'"));
  check('collapsed rail keeps the active page highlighted and labelled', await evaluate("document.getElementById('tab-lib').classList.contains('is-active') && getComputedStyle(document.getElementById('tab-lib')).backgroundColor !== 'rgba(0, 0, 0, 0)' && getComputedStyle(document.getElementById('tab-lib'), '::after').content === '\"游戏库\"' && document.getElementById('tab-lib').getAttribute('aria-label') === '游戏库'"));
  check('collapse preference is stored', await evaluate("JSON.parse(localStorage.getItem('steam-unlock.preferences.v1')).nav === true"));
  await shot('nav-collapsed');
  await send('Page.reload');
  await wait("document.getElementById('envSummary')?.textContent.includes('payload')");
  check('collapsed sidebar survives reload', await evaluate(rail));
  await evaluate("localStorage.removeItem('steam-unlock.preferences.v1')");
  await send('Emulation.setDeviceMetricsOverride', {width: 880, height: 760, deviceScaleFactor: 1, mobile: false});
  await send('Page.reload');
  await wait("document.getElementById('envSummary')?.textContent.includes('payload')");
  check('narrow window collapses the sidebar automatically', await evaluate(rail));
  await send('Emulation.setDeviceMetricsOverride', {width: 1000, height: 760, deviceScaleFactor: 1, mobile: false});
  await evaluate("window.dispatchEvent(new Event('resize'))");
  await wait("!document.getElementById('app').classList.contains('is-nav-collapsed')");
  check('widening restores the expanded sidebar', await evaluate("Math.round(document.querySelector('.sidebar').getBoundingClientRect().width) === 212"));
  await send('Emulation.setDeviceMetricsOverride', {width: 700, height: 560, deviceScaleFactor: 1, mobile: false});
  await evaluate("window.dispatchEvent(new Event('resize'))");
  await wait("getComputedStyle(document.querySelector('.sidebar-bottom')).display === 'none'");
  check('horizontal navigation ignores the collapsed state', await evaluate("!document.getElementById('app').classList.contains('is-nav-collapsed') && document.body.scrollWidth <= innerWidth + 1"));
  await send('Emulation.setDeviceMetricsOverride', {width: 1440, height: 960, deviceScaleFactor: 1, mobile: false});
  check('no JavaScript exceptions', errors.length === 0);
  check('no external network requests', !network.some((url) => /^https?:/.test(url)));
  console.log('PASS ' + checks + ' / FAIL 0');
}
main().catch((error) => { console.error(error.stack); process.exitCode = 1; }).finally(async () => {
  if (socket && socket.readyState === WebSocket.OPEN) { try { await send('Browser.close'); } catch {} socket.close(); }
  browser.kill();
  await delay(300);
  try { fs.rmSync(profile, {recursive: true, force: true}); } catch {}
});
