'use strict';
// Assemble the workbench from repository sources. No Git or neighbouring project is required.
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const dir=path.join(root,'webui','workbench-src');
const output=path.resolve(process.argv[2]||path.join(root,'webui','workbench.html'));
const preview=process.argv[3]?path.resolve(process.argv[3]):null;
const base=fs.readFileSync(path.join(dir,'desktop.src.html'),'utf8');
const outputPanel=base.match(/<section class="dock console"[\s\S]*?<\/section>/)?.[0];
if(!outputPanel)throw Error('Shared log panel missing.');
function shelfController(){
  const js=fs.readFileSync(path.join(dir,'desktop.js'),'utf8');
  const start=js.indexOf('const paths ='),end=js.indexOf('const esc=');
  if(start<0||end<0)throw Error('Shared icon boundary not found');
  const licenseIcons=fs.readFileSync(path.join(dir,'lucide-preview.js'),'utf8');
  return js.slice(0,start)+licenseIcons+'\n'+js.slice(end);
}
function unifiedController(){
  let js=shelfController();
  const edit=(from,to)=>{if(!js.includes(from))throw Error('Unified controller boundary: '+from);js=js.replace(from,()=>to);};
  const cut=(from,to,newText='')=>{const a=js.indexOf(from),b=js.indexOf(to,a+from.length);if(a<0||b<0)throw Error('Unified controller boundary: '+from);js=js.slice(0,a)+newText+js.slice(b);};
  cut('function renderList(){','function showMonitor(', 'function renderList(){refreshGameCards();}\nfunction renderInspector(){unifiedInspectorDraw();}\nfunction pick(id){unifiedPick(id);}\n');
  cut('function clearLibrarySearch()', "$('monitor').addEventListener");
  cut("const splitter=$('splitter');", "document.addEventListener('click',e=>{const target");
  cut("document.addEventListener('keydown',e=>{if($('dialog').open", "document.querySelectorAll('[data-icon]')");
  cut("    case 'search': {", "    case 'snapshot':");
  cut("    case 'dlc':", "    case 'lua':");
  cut("    case 'save-dlc':", "    case 'save-lua':");
  edit("case 'community':case 'dlc':case 'lua':", "case 'community':case 'lua':");
  cut("    case 'pick-search':", "    case 'back-library':");
  cut("    case 'back-library':", "    case 'check-hub':");
  edit("$('dockArrow').innerHTML=ico(open?'down':'up');renderMonitor();", "$('dockArrow').innerHTML=ico(open?'down':'up');syncLogGrip();renderMonitor();");
  edit('  switch(name){', '  if(uAction(name,button))return;\n  switch(name){');
  edit('model.busy={label,subject};if(shelfLayout)syncShelfWork();','model.busy={label,subject};renderInspector();');
  edit('finally{model.busy=null;if(shelfLayout)syncShelfWork();renderMonitor();}', "finally{model.busy=null;renderInspector();if(model.dialog?.kind==='add-games')paintSearchModal();paintClientSettings();if(isClientDialog(model.dialog))paintClientDialog();renderMonitor();}");
  edit('model.dialog={kind,...data};generation++;renderDialog();', 'model.dialog={kind,...data};dlg.dataset.kind=kind;generation++;renderDialog();');
  edit("const first=kind==='settings'?", "const first=kind==='add-games'?$('searchGame'):kind==='settings'?");
  edit("const d=model.dialog, g=d.id?library.get(d.id):null;let title='',html='';", "const d=model.dialog, g=d.id?library.get(d.id):null;let title='',html='';if(uModalContent(d))return;");
  edit("$('dialogTitle').textContent=title;$('dialogBody').innerHTML=html;", "$('dialogTitle').textContent=title;$('dialogBody').innerHTML=(u.detailId?'<button type=\"button\" class=\"flat u-sub-back\" data-action=\"back-game\">'+ico('prev')+'返回游戏详情</button>':'')+html;");
  edit("event(canHub()?'ok':'warn','ManifestHub',plain);renderSetup();", "event(canHub()?'ok':'warn','ManifestHub',plain);renderSetup();paintEnvironment();");
  edit("btn('查看环境','setup')", "btn(u.detailId?'返回游戏详情':'查看环境',u.detailId?'back-game':'setup')");
  edit("renderList();renderInspector();$('dialog').close();event('ok',g.name,'模拟快照", "uAction('detail-done');event('ok',g.name,'模拟快照");
  edit("event('warn',g.name,'条件已变化，请重新预检。');$('dialog').close();", "event('warn',g.name,'条件已变化，请重新预检。');uAction('detail-done');");
  edit("$('dialog').close();renderInspector();event('ok',g.name,'Lua 示例", "uAction('detail-done');event('ok',g.name,'Lua 示例");
  edit("$('dialog').close();renderInspector();event('ok',g.name,'示例 Lua 已替换", "uAction('detail-done');event('ok',g.name,'示例 Lua 已替换");
  edit("if(returnFocus?.isConnected)returnFocus.focus({preventScroll:true});else if(!model.dock)$('setupAction').focus({preventScroll:true});", "delete $('dialog').dataset.kind;if(unifiedModalClosed())return;if(returnFocus?.isConnected&&!returnFocus.closest('[hidden]'))returnFocus.focus({preventScroll:true});");
  edit("if(target.dataset.game){pick(target.dataset.game);$('gameList').focus({preventScroll:true});}","if(target.dataset.game){pick(target.dataset.game);}");
  edit("bindProduct();renderSetup();renderList();renderInspector();showMonitor(window.innerHeight>=740);", "bindProduct();bindUnified();renderSetup();uGo('lib',{focus:false});showMonitor(false);");
  return js;
}
function unifiedScript(file){
  let js=fs.readFileSync(path.join(dir,file),'utf8').replace("classList?.contains('shelf-layout')","classList?.contains('unified-layout')");
  if(file==='desktop.model.js')js=js.replace(/function exampleLua\(g\)[^\n]*/, 'function exampleLua(g){return demoLuaText(g);}');
  if(file==='desktop.product.js'){
    js=js.replace('preferences.sources.map(x=>','defaultSources.map(x=>').replace('主题和来源保存在当前浏览器','主题保存在当前浏览器');
    const marker="  const logs=currentLogs();";
    const status="  $('uTaskLabel').textContent=model.busy?'任务运行中':'任务与日志';$('monitor').dataset.running=String(Boolean(model.busy));\n";
    if(!js.includes(marker))throw Error('Unified task label boundary');
    js=js.replace(marker,()=>status.replace('\\n','\n')+marker);
  }
  return js;
}
const unified=fs.readFileSync(path.join(dir,'unified.src.html'),'utf8')
  .replace('<!--OUTPUT-->',()=>outputPanel)
  .replace('<!--STYLE-->',()=>'<style>\n'+['desktop.css','shelf.tokens.css','desktop.shelf.css','unified.css'].map(file=>fs.readFileSync(path.join(dir,file),'utf8').replaceAll('.shelf-layout','.unified-layout')).join('\n')+'\n</style>')
  .replace('<!--SCRIPT-->',()=>'<script>\n'+['redesign.art.js','desktop.model.js','desktop.product.js','unified.detail.js','unified.js','unified.interactions.js','unified.managers.js'].map(file=>unifiedScript(file)).join('\n')+'\n'+unifiedController().replace(/<\/script/gi,'<\\/script')+'\n</script>');
if(preview){fs.mkdirSync(path.dirname(preview),{recursive:true});fs.writeFileSync(preview,unified);console.log('Generated '+preview);}
// Production variant: same shell, explicit local HTTP adapter, no offline catalogue at runtime.
let liveJs=['redesign.art.js','desktop.model.js','desktop.product.js','unified.detail.js','unified.js','unified.interactions.js','unified.managers.js'].map(unifiedScript).join('\n')+'\n'+unifiedController();
const changeLive=(from,to)=>{if(!liveJs.includes(from))throw Error('Live workbench boundary: '+from);liveJs=liveJs.replace(from,()=>to);};
const liveProject=path.join(root,'webui');
changeLive("bindProduct();bindUnified();renderSetup();uGo('lib',{focus:false});showMonitor(false);",fs.readFileSync(path.join(liveProject,'workbench.live.js'),'utf8')+"\nmodel.steam=false;model.kernel=false;bindProduct();bindUnified();bindLiveForms();renderSetup();uGo('lib',{focus:false});showMonitor(false);startLive();");
changeLive('seedUnified();bindUnifiedInteractions();','library.clear();events.length=0;bindUnifiedInteractions();');
changeLive('runCandidateSearch(e.target);','runLiveSearch(e.target);');
changeLive('  if(uAction(name,button))return;','  if(liveAction(name,button)||uAction(name,button))return;');
changeLive("const text=luaChangeMode(m.original,$('uLuaModeChoice').value);", "const text=luaChangeMode(m.original,$('uLuaModeChoice').value);if(text!==m.original){saveLiveLua(m.id,text,()=>{if(manager===m&&dlg.open)dlg.close();});}else dlg.close();break;");
changeLive("if(isClientDialog(d)){paintClientDialog();return true;}", `if(d.kind==='key-live'){paintLiveKey();return true;}
  if(d.kind==='path-live'){liveFolderForm();return true;}
  if(d.kind==='kernel-live'){$('dialogTitle').textContent='安装 / 修复内核';$('dialogBody').innerHTML='<p>确认后安装到当前 Steam 目录。请先完全退出 Steam；此操作不会禁止自动更新。</p><div class="dialog-actions">'+btn('取消','close-dialog')+btn('确认安装','install-live-kernel',{primary:true,extra:live.health?.steam_running?'disabled':''})+'</div>';return true;}
  if(d.kind==='hub-live'){$('dialogTitle').textContent='从 Hub 更新配置';$('dialogBody').innerHTML='<p>'+esc(canHub()?'该操作会实际更新本地配置，不只是检查。':'请先在设置中验证 Hub Key。')+'</p><div class="dialog-actions">'+btn('返回详情','back-game')+btn('确认更新','confirm-live-hub',{primary:true,extra:!canHub()?'disabled':''})+'</div>';return true;}
  if(isClientDialog(d)){paintClientDialog();return true;}`);
changeLive("if(page==='settings'){paintEnvironment();paintClientSettings();}","if(page==='settings'){paintEnvironment();paintClientSettings();refreshWatchState(true);}");
changeLive("const first=kind==='add-games'?$('searchGame'):","const first=kind==='add-games'?$('searchGame'):kind==='trainer-live'?$('uTrainerQuery'):");
changeLive("${btn('管理 Mod','manage-workshop')}</div></section>", '${btn(\'管理 Mod\',\'manage-workshop\')}</div></section><section class="maintenance-row"><div class="row-title"><span class="row-icon">${ico(\'import\')}</span><h3>修改器</h3></div><div class="row-info"><p>按当前游戏名称搜索修改器，下载到程序目录的 trainers/。</p></div><div class="row-actions">${btn(\'搜索修改器\',\'open-trainer\',{icon:\'search\'})}</div></section>');
changeLive(' · 含 ${records.filter(x=>x.synthetic).length} 款虚构测试条目','');
changeLive('${ico(\'search\')}<strong>没有符合条件的游戏</strong>${uButton(\'清除筛选\',\'clear-filter\')}', '${ico(\'search\')}<strong>${live.loading?\'正在读取本地游戏库…\':live.error?esc(live.error):\'没有符合条件的游戏\'}</strong>${live.loading?\'\':live.error?uButton(\'重试\',\'live-reload\'):uButton(\'清除筛选\',\'clear-filter\')}');
changeLive('g.synthetic?sampleCover():gameArt(g)', "g.image?'<img src=\"'+esc(g.image)+'\" loading=\"lazy\" alt=\"\">':ico('gamepad')");
changeLive('g.synthetic?sampleCover(g):gameArt(g)', "g.image?'<img src=\"'+esc(g.image)+'\" alt=\"\">':ico('gamepad')");
changeLive('esc(luaModeLabel(luaMode(exampleLua(g))))', "esc(({fixed:'固定版本',auto:'自动选择',mixed:'混合',unavailable:'不可用'})[g.serverMode]||'未识别')");
changeLive('${esc(snapshotLabel(g.local))}', "${g.buildid?'Build '+esc(g.buildid):'未记录 Build'} · ${g.manifests} 份清单缓存");
changeLive('${esc(hint)}</p>', '${esc(hubBusy?hint:g.note||hint)}</p>');
changeLive('const needsUpdate = g => g.local < expectedVersion(g);','const needsUpdate = g => g.liveAttention===true;');
changeLive('function exampleLua(g){return demoLuaText(g);}',"function exampleLua(g){return g.lua??'';}");
changeLive('离线示例目录 · 已校验当前结果的 App ID。真实来源尚未接入。','Steam 商店 · 请选择已核对名称与 App ID 的结果。');
changeLive('正在搜索示例库…','正在搜索 Steam 商店…');
changeLive("${library.has(g.id)?' · 已入库':''}","${library.has(g.id)?' · 已入库':g.verified?'':' · 未验证商店名称'}");
changeLive('!existing&&(!ready()||model.busy)','!existing&&(!ready()||model.busy||!chosen.verified)');
changeLive("b.disabled=Boolean(model.busy);", "b.disabled=b.dataset.action==='client-downgrade'?(Boolean(model.busy)||!live.health?.steam_ok||live.health?.steam_running||String(live.health?.client?.target?.version)!=='1779486452'):Boolean(model.busy);");
changeLive("btn(hubBusy?'正在检查…':'从 Hub 更新','check-hub',{icon:hubBusy?'loader':'refresh',primary:true,extra:hubBusy?'disabled data-loading=\"true\" aria-busy=\"true\"':model.busy?'disabled':''})", "btn('比对版本','check-hub',{icon:'refresh',primary:true,extra:model.busy?'disabled':''})");
changeLive('<span class="mono">${count} / ${g.dlc.length}</span>','<span class="mono">${dlcMetric(g)}</span>');
changeLive("<p>${g.dlc.length?'仅统计配置记录，不代表已购买或安装。':'当前没有示例 DLC 条目。'}</p>",'<p>${dlcNote(g)}</p>');
liveJs=liveJs.replaceAll('离线演示：不修改真实 Steam。','确认后会实际更改 Steam 客户端。请先完全退出 Steam。').replaceAll('示例客户端已固定到目标版本','客户端已固定到目标版本').replaceAll('正在应用示例操作','正在执行客户端操作').replaceAll('内容只保存在预览内存，不执行，不写入文件。','保存会写入该游戏的本地 Lua。写入前由服务备份。').replaceAll('保存示例编辑','保存编辑').replaceAll('内容只用于模拟预览，不会执行或写入 Steam。','文件不会执行。确认后服务会校验目标和配置，再备份并替换。').replaceAll('已生成示例预览，不验证真实 Lua。只替换文本，','已生成文本预览。确认后仍会由本地服务预检。仅替换 Lua，').replaceAll('示例内核就绪','内核就绪').replaceAll('已检测（离线示例）','已检测').replaceAll('已就绪（模拟）','已就绪').replaceAll('模拟配置','安装 / 修复');
liveJs=liveJs.replace(/function aboutContent\(\)\{[^\n]+/,()=>"function aboutContent(){return '<p>Steam Unlock · 本地工作台</p><p>搜索、游戏配置和客户端操作由本地服务处理。</p><div class=\"dialog-actions\"><a href=\"/legacy\">打开旧版工作台</a>'+btn('关闭','close-dialog')+'</div>';}");
const liveHtml=unified.slice(0,unified.lastIndexOf('<script>'))
  .replace("connect-src 'none'","connect-src 'self'").replace('img-src data:',"img-src data: 'self'")
  .replace(' 离线预览</span>',' 本地工作台</span>')
  .replace('</style>','.u-preview-art img,.u-detail-cover img,.u-entry-thumb img{width:100%;height:100%;object-fit:cover;display:block}.u-preview-art>.svg,.u-detail-cover>.svg{margin:auto;position:relative;top:calc(50% - 8px);color:var(--ui-muted)}.u-live-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:8px;padding:5px 3px;border-bottom:1px solid var(--ui-divider)}.u-live-row:last-child{border-bottom:0}.u-live-actions{display:flex;gap:4px;flex:none}.u-live-actions .btn{white-space:nowrap;min-height:26px}.u-live-progress{height:4px;margin:6px 0;border-radius:2px;background:var(--ui-raised);overflow:hidden}.u-live-progress>i{display:block;height:100%;background:var(--ui-accent)}.u-live-steps{margin:0;padding-left:18px;font-size:12px;color:var(--ui-muted);display:grid;gap:2px}.u-key-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.u-key-row .input-text{flex:1;min-width:220px}</style>');
new (require('node:vm').Script)(liveJs,{filename:'workbench inline script'});
fs.mkdirSync(path.dirname(output),{recursive:true});
fs.writeFileSync(output,liveHtml+'<script>\n'+liveJs.replace(/<\/script/gi,'<\\/script')+'\n</script></body></html>');
console.log('Generated '+output);
