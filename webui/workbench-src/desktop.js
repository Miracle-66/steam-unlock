'use strict';
const $ = id => document.getElementById(id);
const shelfLayout=document.documentElement.classList?.contains('shelf-layout')??false;
const paths = {
  gamepad:'<path d="M5 7h14a2 2 0 0 1 2 2l1 6a2 2 0 0 1-3 2l-3-2H8l-3 2a2 2 0 0 1-3-2l1-6a2 2 0 0 1 2-2Z"/><path d="M6 11h4m-2-2v4m7-1h.1m3-2h.1"/>',
  plus:'<path d="M12 5v14M5 12h14"/>', import:'<path d="M12 3v12m-4-4 4 4 4-4M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>', refresh:'<path d="M20 10a8 8 0 0 0-14-4L4 8m0-5v5h5m-5 6a8 8 0 0 0 14 4l2-2m0 5v-5h-5"/>', settings:'<circle cx="12" cy="12" r="3"/><path d="m10 3-.6 2.7-2.1 1.2-2.6-.8-2 3.4 2 1.9v2.3l-2 1.9 2 3.4 2.6-.8 2.1 1.2.6 2.6h4l.6-2.6 2.1-1.2 2.6.8 2-3.4-2-1.9v-2.3l2-1.9-2-3.4-2.6.8-2.1-1.2L14 3Z"/>', compare:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16M6 8h3m-3 4h3m6-4h3m-3 4h3"/>', split:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M10 5v14"/>', grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>', search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 4.5 4.5"/>', down:'<path d="m6 9 6 6 6-6"/>', up:'<path d="m6 15 6-6 6 6"/>', activity:'<path d="M3 12h4l3-6 4 12 3-6h4"/>', close:'<path d="m6 6 12 12M6 18 18 6"/>', clock:'<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3 2"/>', warning:'<path d="M12 8v4m0 4h.01M10.4 4 3 17a1.5 1.5 0 0 0 1.3 2.3h15.4A1.5 1.5 0 0 0 21 17L13.6 4a1.8 1.8 0 0 0-3.2 0Z"/>', check:'<path d="m5 12 4 4 10-10"/>', minus:'<path d="M7 12h10"/>', box:'<path d="m3 7 9-4 9 4v10l-9 4-9-4V7Zm0 0 9 4 9-4m-9 4v10"/>', list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h1m-1 6h1m-1 6h1"/>', info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>', play:'<path d="m8 5 12 7-12 7V5Z"/>'
};
paths.external='<path d="M13 5h6v6m0-6-8 8m5 1v5H5V8h5"/>';
paths.terminal='<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m7 9 3 3-3 3m6 0h4"/>';
const ico=name=>`<svg class="svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]||''}</svg>`;
const esc=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const btn=(text,action,{icon='',primary=false,extra=''}={})=>`<button type="button" class="btn${primary?' primary':''}" data-action="${action}" ${extra}>${icon?ico(icon):''}${text}</button>`;
const tag=(label,tone='neutral')=>`<span class="status ${tone}">${esc(label)}</span>`;
const mini=g=>`<span class="thumb">${gameArt(g,true)}</span>`;
const checkText={update:'Hub 有较新快照，核对后可更新。',missing:'Hub 暂无所需版本。可以查社区，或用本地 Lua 替换。',current:'本地不早于 Hub 返回的版本。'};
let returnFocus, noticeTimer, generation=0;
function notice(text){$('message').textContent=text;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>$('message').textContent='',4400);}
function event(kind,game,text){events.push({kind,game,text,time:now()});if(events.length>300)events.shift();renderMonitor();if(kind!=='info')notice(text);}
function table(head,rows){return `<div class="table-wrap"><table class="table"><thead><tr>${head.map(x=>`<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(x=>`<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;}
function renderSetup(){
  const done=ready(), e=$('setupStrip');
  e.dataset.ready=String(done);$('monitor').dataset.ready=String(done);
  e.innerHTML=`<strong class="setup-title">${done?'环境就绪':'首次配置 · '+setupDone()+'/3'}</strong><div class="setup-pills"><button class="setup-pill" data-action="setup" type="button"><i class="setup-dot ${model.steam?'ok':'bad'}"></i> Steam 路径 · ${model.steam?'已检测':'未检测'}</button><button class="setup-pill" data-action="setup" type="button"><i class="setup-dot ${model.kernel?'ok':''}"></i> 内核 · ${model.kernel?'就绪':'待注入'}</button><button class="setup-pill" data-action="key" type="button"><i class="setup-dot ${canHub()?'ok':['expired','error'].includes(model.key)?'bad':''}"></i> Hub Key · ${keyText()}</button></div><button class="flat" data-action="setup" type="button" id="setupAction">${done?'检查环境':'继续配置'} ${ico('play')}</button>`;
}
function renderList(){const list=$('gameList'),rows=shelfLayout?recentShelfRows():listGames(),scroll=list.scrollTop,horizontal=list.scrollLeft;
  if(!rows.some(g=>g.id===model.id))model.id=rows[0]?.id??null;
  $('libraryTotal').textContent=shelfLayout?rows.length:library.size;$('visibleCount').textContent=`显示 ${rows.length} / ${library.size} 款`;
  list.innerHTML=rows.length?rows.map(g=>shelfLayout?shelfCard(g):`<div class="list-row" role="option" id="game-${g.id}" data-game="${g.id}" aria-selected="${g.id===model.id}">${mini(g)}<span><b>${esc(g.name)}</b><small>${needsUpdate(g)?'本地快照待核对':g.installed?'Steam 已安装':'Steam 未安装'}</small></span><span class="${needsUpdate(g)?'mark-warn':g.installed?'mark-ok':'mark-idle'}">${ico(needsUpdate(g)?'warning':g.installed?'check':'minus')}</span></div>`).join(''):'<div class="empty">没有匹配的游戏。</div>';
  if(model.id)list.setAttribute('aria-activedescendant','game-'+model.id);else list.removeAttribute('aria-activedescendant');list.scrollTop=scroll;list.scrollLeft=horizontal;if(shelfLayout)refreshShelfNav(rows);
}
function row(icon,title,desc,actions,emphasis=false,foot=''){return `<section class="flow-row${emphasis?' emphasis':''}${foot?' lua-row':''}"><span class="flow-icon">${ico(icon)}</span><div><h3>${title}</h3><p>${desc}</p></div><div class="flow-actions">${actions}</div>${foot}</section>`;}
function renderInspector(reset=false){
  const el=$('inspector'), g=library.get(model.id), oldAction=el.contains(document.activeElement)?document.activeElement.dataset.action:null;
  if(!g){el.innerHTML=shelfLayout?shelfEmpty():'<div class="empty">没有可管理的游戏。可在上方搜索并添加。</div>';return;}
  const outdated=needsUpdate(g), n=g.dlc.filter(d=>d.included).length;
  const snapshotHint=g.checked?checkText[g.checked]:outdated?'已知版本较新，默认从 Hub 更新；无所需版本时提供备用来源。':'未检查远端版本。';
  el.innerHTML=shelfLayout?shelfInspector(g):`<article class="game-sheet"><header class="game-heading"><div class="game-kicker"><span>游戏管理</span><span class="kicker-rule"></span><span class="snapshot-code">APP ${g.id}</span></div><h2 id="gameTitle" tabindex="-1">${esc(g.name)}</h2><div class="game-meta">${tag(g.installed?'Steam 已安装':'Steam 未安装',g.installed?'ok':'neutral')}${tag(outdated?'快照待核对':'本地快照已记录',outdated?'warn':'neutral')}</div></header>
  <div class="workspace-canvas"><div class="flow">
  ${row('refresh','更新快照',`本地 <span class="snapshot-code">${snapshotLabel(g.local)}</span> · ${snapshotHint}`,btn('从 Hub 更新','check-hub',{icon:'refresh',primary:true})+(g.checked==='missing'?btn('查社区候选','community',{icon:'search'}):''),outdated)}
  ${row('box','DLC',g.dlc.length?`当前配置记录了 ${n} / ${g.dlc.length} 项示例 DLC。`:'当前配置没有 DLC 记录。',btn('管理 DLC','dlc'))}
  ${row('list','Lua 配置',`来源：${esc(g.source)}。查看、编辑，或先预检替换。`,btn('编辑 Lua','lua')+btn('替换 Lua','replace',{icon:'import'}),false,sourceLinks(g))}
  </div><aside class="cover-panel" aria-label="游戏展示"><div class="cover-stage" data-art="${g.art}"><div class="cover-scenery" aria-hidden="true">${landscape(g)}</div><div class="cover-plate" aria-hidden="true">${gameArt(g)}</div></div><div class="cover-caption"><span>${esc(g.genre)}</span><span class="snapshot-code">#${g.id}</span></div></aside></div></article>`;
  if(reset)$('main').scrollTop=0;
  if(oldAction)el.querySelector(`[data-action="${oldAction}"]`)?.focus({preventScroll:true});
}
function pick(id){if(!library.has(id))return;if(shelfLayout){markShelfUse(id);if(shelfLibrary.open)showFullLibrary(false);}const changed=model.id!==id;model.id=id;renderList();renderInspector(changed);$('game-'+id)?.scrollIntoView({block:'nearest',inline:'nearest'});}
function showMonitor(open){model.dock=open;$('dock').hidden=!open;$('openDock').setAttribute('aria-expanded',String(open));$('monitor').setAttribute('aria-expanded',String(open));$('dockArrow').innerHTML=ico(open?'down':'up');renderMonitor();}
async function work(label,subject,run){
  if(model.busy){notice('有任务正在处理，请稍候。');return;}
  model.busy={label,subject};if(shelfLayout)syncShelfWork();event('info',subject,'开始：'+label+'。');notice(label+'…');
  try{await new Promise(r=>setTimeout(r,560));run();}
  finally{model.busy=null;if(shelfLayout)syncShelfWork();renderMonitor();}
}
function open(kind,data={}){
  const dlg=$('dialog');if(!dlg.open)returnFocus=document.activeElement;
  model.dialog={kind,...data};generation++;renderDialog();
  if(!dlg.open)dlg.showModal();
  const first=kind==='settings'?$('themeSetting'):kind==='lua'?$('luaText'):kind==='key'?$('keyScenario'):kind==='search'?$('dialogBody').querySelector('[data-action="pick-search"]'):null;
  (first||$('closeDialog')).focus({preventScroll:true});
}
const envRow=(title,label,tone,desc,controls='')=>`<div class="env-row"><div><b>${title}</b>${tag(label,tone)}<p>${desc}</p></div><div class="flow-actions">${controls}</div></div>`;
function renderDialog(){
  const d=model.dialog, g=d.id?library.get(d.id):null;let title='',html='';
  switch(d.kind){
    case 'about': title='关于 Steam Unlock';html=aboutContent();break;
    case 'settings': title='设置';html=settingsContent();break;
    case 'clear-log': title='清空输出日志';html=`<p>将清空本次会话的全部 ${events.length} 条历史日志，包括当前未显示的条目。正在运行的任务不会停止。</p><div class="dialog-actions">${btn('取消','close-dialog')}${btn('确认清空','confirm-clear-log',{primary:true})}</div>`;break;
    case 'setup':
      title=ready()?'环境状态':'首次配置 · '+setupDone()+'/3';
      html=`<p>先确认 Steam 路径，再处理内核与 Hub Key。以下按钮只改变演示状态。</p><div class="wizard">
      ${envRow('1. Steam 路径',model.steam?'已检测':'未检测',model.steam?'ok':'warn','离线样例 · 不读取真实 Steam 目录。',btn('重新检测','detect-steam'))}
      ${envRow('2. 内核',model.kernel?'就绪':'待注入',model.kernel?'ok':'warn',model.kernel?'示例内核检测通过。':'首次使用需完成内核步骤。',btn(model.kernel?'重新检查':'模拟注入','kernel',{primary:!model.kernel}))}
      ${envRow('3. ManifestHub Key',keyText(),canHub()?'ok':model.key==='unset'?'warn':'bad','Hub 路径需要有效 Key；社区候选不依赖 Hub Key。',btn(canHub()?'重新验证':'设置 / 验证','key',{primary:model.kernel&&!canHub()}))}</div><div class="dialog-actions">${btn('查看输出日志','monitor')}${model.search?btn('返回添加','resume-search',{primary:ready()}):''}</div>`;
      break;
    case 'key':
      title='验证 ManifestHub Key';
      html=`<p>当前：${keyText()}。此预览不输入、不保存真实 Key；选择一种结果即可演示验证。</p><div class="setting-row"><label for="keyScenario">模拟结果</label><select id="keyScenario"${d.checking?' disabled':''}><option value="valid">验证通过</option><option value="expired">Key 已过期</option><option value="error">验证失败</option></select></div><p id="keyResult" role="status">${d.checking?'正在验证…':d.feedback||''}</p><div class="dialog-actions">${btn('查看环境','setup')}${btn('模拟验证','validate-key',{primary:true,extra:d.checking?'disabled':''})}</div>`;
      break;
    case 'search': {
      const s=model.search;title='搜索并添加游戏';
      html=`<p>搜索「${esc(s.query)}」 · ${s.results.length} 个示例结果</p>${s.results.length?`<div class="dialog-results">${s.results.map(item=>`<button type="button" class="dialog-choice" data-action="pick-search" data-id="${item.id}" aria-pressed="${s.picked===item.id}">${mini(item)}<b>${esc(item.name)}</b><small>${library.has(item.id)?'已添加 · ':''}${item.id}</small></button>`).join('')}</div>`:'<div class="next-hint">没有匹配项。可以试试「泰拉瑞亚」或 105600。</div>'}<p class="next-hint">${s.picked&&library.has(s.picked)?'此游戏已在库内，可以直接管理。':!ready()?'可以先搜索。确认添加前，需完成首次配置。':'添加后将自动打开该游戏的管理工作区。'}</p><div class="dialog-actions">${!ready()&&s.results.length&&!(s.picked&&library.has(s.picked))?btn('继续首次配置','setup',{primary:true}):''}${btn(s.picked&&library.has(s.picked)?'打开游戏':'确认添加','confirm-add',{primary:ready()||library.has(s.picked),extra:!s.picked||(!ready()&&!library.has(s.picked))||d.adding?'disabled':''})}</div>`;
      break;
    }
    case 'snapshot':
      title='更新快照 · '+g.name;
      html=d.plan?`<p>预检完成。确认后才会替换模拟快照。</p>${table(['项目','当前','拟替换'],[['快照',snapshotLabel(d.plan.from),snapshotLabel(d.plan.to)],['来源',esc(g.source),d.plan.source==='hub'?'ManifestHub（模拟）':'社区候选（模拟）']])}<div class="dialog-actions">${btn('取消','close-dialog')}${btn('确认更新快照','apply-snapshot',{primary:true})}</div>`:`<div class="next-hint">${g.checked==='missing'?'Hub 没有比本地更新的所需快照。本地配置未变更。':'未发现比本地更新的 Hub 快照。本地配置未变更。'}</div>${table(['对象','版本'],[['本地',snapshotLabel(g.local)],['Hub 返回',snapshotLabel(g.hub)]])}<div class="dialog-actions">${btn('替换本地 Lua','replace')}${btn('查社区候选','community',{primary:true})}</div>`;
      break;
    case 'community':
      title='社区候选 · '+g.name;
      html=`<p>只显示当前 App ID ${g.id} 的离线示例。查询不依赖 Hub Key。</p>${g.id==='1145350'&&g.local<42?`${table(['示例来源','内容','状态'],[['社区候选 A','Lua + 快照 '+snapshotLabel(42),tag('候选可预检','ok')],['社区候选 B','—',tag('未找到','neutral')]])}<div class="dialog-actions">${btn('预检并比较','community-preview',{primary:true})}</div>`:`<div class="next-hint">没有找到适用的较新示例。已有文件时，可以从当前游戏的「替换 Lua」继续。</div><div class="dialog-actions">${btn('替换 Lua','replace',{primary:true})}</div>`}`;
      break;
    case 'dlc':
      title='DLC 管理 · '+g.name;
      html=`<p>这里管理 Lua 配置里记录的 DLC，仅作示例。不代表已购买或已安装。</p>${g.dlc.length?`${table(['DLC 条目','纳入配置'],g.dlc.map((item,i)=>[esc(item.name),`<label class="dlc-toggle"><input type="checkbox" data-dlc="${i}" ${item.included?'checked':''} aria-label="纳入 ${esc(item.name)}">纳入</label>`]))}<div class="dialog-actions">${btn('保存示例选择','save-dlc',{primary:true})}</div>`:'<div class="next-hint">当前配置没有可管理的 DLC 条目。可以在 Lua 编辑器查看配置文本。</div><div class="dialog-actions">'+btn('打开 Lua 编辑器','lua',{primary:true})+'</div>'}`;
      break;
    case 'lua':
      title='编辑 Lua · '+g.name;
      html=`<p>内容只保存在预览内存，不执行，不写入文件。</p>${sourceBox(g)}<label for="luaText">当前配置文本</label><textarea id="luaText" rows="8" spellcheck="false">${esc(exampleLua(g))}</textarea><div class="dialog-actions">${btn('取消','close-dialog')}${btn('保存示例编辑','save-lua',{primary:true})}</div>`;
      break;
    case 'replace':
      title='替换 Lua · '+g.name;
      html=d.preview?`<div class="next-hint">已生成示例预览，不验证真实 Lua。只替换文本，<strong>不会更新快照</strong>。</div><p>目标 App ID：${g.id} · 快照保持 ${snapshotLabel(g.local)}</p><pre class="diff">${esc(d.text)}</pre><div class="dialog-actions">${btn('返回修改','replace-back')}${btn('确认替换 Lua','apply-lua',{primary:true})}</div>`:`<p>粘贴文本，或选取已下载的 .lua 文件。内容只用于模拟预览，不会执行或写入 Steam。</p>${sourceBox(g)}<input id="luaFile" class="file-pick" type="file" accept=".lua" aria-label="选择本地 Lua 文件"><label for="replacement">替换内容</label><textarea id="replacement" rows="6" spellcheck="false">${esc(d.text||'')}</textarea><p id="replaceHint" role="status"></p><div class="dialog-actions">${btn('填入示例','sample-lua')}${btn('预检替换','preview-lua',{primary:true})}</div>`;
      break;
  }
  $('dialogTitle').textContent=title;$('dialogBody').innerHTML=html;
  if(d.kind==='key'&&d.value)$('keyScenario').value=d.value;
}
function checkHub(g){
  if(!g)return;
  if(!canHub()){event('warn',g.name,'Hub 检查被阻止：Key '+keyText()+'。');open('key');return;}
  const start=generation;
  work('检查 Hub 快照',g.name,()=>{const state=checkSnapshot(g);renderInspector();if(state==='blocked'){event('warn',g.name,'检查期间 Hub Key 状态已变化。');return;}event(state==='missing'?'warn':'ok',g.name,checkText[state]);if(generation===start&&model.id===g.id)open('snapshot',{id:g.id,plan:proposeSnapshot(g,'hub')});});
}
function action(name,button){
  const d=model.dialog;const id=d?.id||model.id,g=library.get(id);
  switch(name){
    case 'settings':case 'about':open(name);break;
    case 'source-defaults':for(const [i,item] of defaultSources.entries()){$('sourceName'+i).value=item.name;$('sourceUrl'+i).value=item.url;}$('settingsError').textContent='已填入默认来源，保存后生效。';break;
    case 'export-log':exportLogs();break;
    case 'clear-log':if(events.length)open('clear-log');break;
    case 'confirm-clear-log':events.length=0;renderMonitor();$('dialog').close();notice('已清空本次会话日志。');break;
    case 'setup':open('setup');break;
    case 'key':open('key');break;
    case 'resume-search':if(model.search)open('search');break;
    case 'close-dialog':$('dialog').close();break;
    case 'monitor':if($('dialog').open)$('dialog').close();showMonitor(true);$('openDock').focus();break;
    case 'detect-steam':model.steam=true;event('ok','Steam 环境','已重新检测示例路径。');renderSetup();open('setup');break;
    case 'kernel':model.kernel=true;event('ok','内核','示例内核状态已就绪，未操作真实 Steam。');renderSetup();open('setup');break;
    case 'validate-key': {
      if(model.busy){notice('已有任务在运行。');break;}
      const value=$('keyScenario').value, current=d;d.value=value;d.checking=true;renderDialog();$('closeDialog').focus();
      work('验证 Hub Key','ManifestHub',()=>{model.key=value;const plain='模拟验证结果：'+keyText()+'。';event(canHub()?'ok':'warn','ManifestHub',plain);renderSetup();if(model.dialog===current){d.checking=false;d.feedback=plain;renderDialog();$('dialogBody').querySelector('[data-action="setup"]').focus();}});break;
    }
    case 'pick-search':model.search.picked=button.dataset.id;renderDialog();($('dialogBody').querySelector('[data-action="confirm-add"]:not(:disabled)')||$('dialogBody').querySelector('[data-action="setup"]'))?.focus();break;
    case 'confirm-add': {
      const selected=model.search?.picked;if(!selected)break;
      if(library.has(selected)){$('dialog').close();clearLibrarySearch();pick(selected);break;}
      if(!ready()||model.busy)break;
      const current=d;d.adding=true;renderDialog();$('closeDialog').focus();
      work('准备并添加游戏',findGame(selected).name,()=>{const newGame=addToLibrary(selected);if(!newGame){event('error','添加游戏','首配状态变化，未添加。');if(model.dialog===current){d.adding=false;renderDialog();}return;}if(model.dialog===current)$('dialog').close();model.search=null;clearLibrarySearch();pick(newGame.id);event('ok',newGame.name,'添加完成，已在游戏库打开。');});break;
    }
    case 'back-library':showFullLibrary(true,{returning:true});break;
    case 'clear-filter':clearLibrarySearch();renderList();renderInspector();$('librarySearch').focus();break;
    case 'check-hub':checkHub(g);break;
    case 'community':case 'dlc':case 'lua':case 'replace':if(g)open(name,{id:g.id});break;
    case 'community-preview':{const plan=proposeSnapshot(g,'community');if(plan)open('snapshot',{id:g.id,plan});break;}
    case 'apply-snapshot':if(applySnapshot(d.plan)){renderList();renderInspector();$('dialog').close();event('ok',g.name,'模拟快照已更新为 '+snapshotLabel(g.local)+'。');}else{event('warn',g.name,'条件已变化，请重新预检。');$('dialog').close();}break;
    case 'save-dlc':$('dialogBody').querySelectorAll('[data-dlc]').forEach(input=>g.dlc[Number(input.dataset.dlc)].included=input.checked);$('dialog').close();renderInspector();event('ok',g.name,'示例 DLC 选择已保存。');break;
    case 'save-lua':g.lua=$('luaText').value;g.source='示例手动编辑';$('dialog').close();renderInspector();event('ok',g.name,'Lua 示例编辑已保存；快照未改变。');break;
    case 'sample-lua':$('replacement').value='-- 离线示例替换文本\n-- 目标 App ID：'+g.id;$('replacement').focus();break;
    case 'preview-lua':{const text=$('replacement').value;if(!text.trim()){$('replaceHint').textContent='请先填入替换内容。';break;}open('replace',{id:g.id,text,preview:true});break;}
    case 'replace-back':open('replace',{id:g.id,text:d.text});break;
    case 'apply-lua':g.lua=d.text;g.source='示例替换';$('dialog').close();renderInspector();event('ok',g.name,'示例 Lua 已替换；快照未改变。');break;
  }
}
function clearLibrarySearch(){if(!shelfLayout){model.query='';$('librarySearch').value='';}}
$('globalSearch').addEventListener('submit',e=>{e.preventDefault();const query=$('searchGame').value.trim();if(!query)return;const results=searchCatalog(query);model.search={query,results,picked:results.length===1?results[0].id:null};open('search');});
if(!shelfLayout)$('librarySearch').addEventListener('input',e=>{model.query=e.target.value;renderList();renderInspector(true);});
$('gameList').addEventListener('keydown',e=>{if(!(shelfLayout?['ArrowLeft','ArrowRight','Home','End','Enter']:['ArrowUp','ArrowDown','Home','End','Enter']).includes(e.key))return;const rows=shelfLayout?recentShelfRows():listGames();if(!rows.length)return;e.preventDefault();const i=rows.findIndex(g=>g.id===model.id);if(e.key==='Enter'){$('gameTitle')?.focus();return;}const next=e.key==='Home'?0:e.key==='End'?rows.length-1:Math.max(0,Math.min(rows.length-1,i+(['ArrowDown','ArrowRight'].includes(e.key)?1:-1)));pick(rows[next].id);});
$('monitor').addEventListener('click',()=>showMonitor(!model.dock));
$('openDock').addEventListener('click',()=>showMonitor(!model.dock));
$('closeDock').addEventListener('click',()=>{showMonitor(false);$('openDock').focus();});
$('closeDialog').addEventListener('click',()=>$('dialog').close());
$('dialog').addEventListener('close',()=>{if($('dialog').open)return;model.dialog=null;generation++;if(returnFocus?.isConnected)returnFocus.focus({preventScroll:true});else if(!model.dock)$('setupAction').focus({preventScroll:true});});
const splitter=$('splitter');
if(splitter){
function setSplit(raw){const max=Math.max(175,Math.min(350,Math.floor(innerWidth*.43))), w=Math.max(175,Math.min(max,Math.round(raw)));$('app').style.setProperty('--split',w+'px');splitter.setAttribute('aria-valuenow',w);splitter.setAttribute('aria-valuemax',max);}
splitter.addEventListener('pointerdown',e=>{if(e.button===0){e.preventDefault();splitter.focus();splitter.setPointerCapture(e.pointerId);splitter.classList.add('dragging');}});
splitter.addEventListener('pointermove',e=>{if(splitter.hasPointerCapture(e.pointerId))setSplit(e.clientX);});splitter.addEventListener('lostpointercapture',()=>splitter.classList.remove('dragging'));
splitter.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();setSplit(document.querySelector('.library').clientWidth+(e.key==='ArrowRight'?16:-16));});
}
document.addEventListener('click',e=>{const target=e.target.closest('[data-action],[data-game]');if(!target)return;if(target.dataset.game){pick(target.dataset.game);$('gameList').focus({preventScroll:true});}else action(target.dataset.action,target);});
document.addEventListener('keydown',e=>{if($('dialog').open||!(e.ctrlKey||e.metaKey))return;const key=e.key.toLowerCase();if(!['k','f','j'].includes(key))return;e.preventDefault();if(key==='j'){$('openDock').click();$('openDock').focus();}else {if(shelfLayout&&key==='f')showFullLibrary(true);const node=$(key==='k'?'searchGame':'librarySearch');node.focus();node.select();}});
if(shelfLayout){seedLargeShelf();bindFullLibrary();bindShelfNav();}
document.querySelectorAll('[data-icon]').forEach(e=>e.innerHTML=ico(e.dataset.icon));
bindProduct();renderSetup();renderList();renderInspector();showMonitor(window.innerHeight>=740);
