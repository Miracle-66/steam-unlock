'use strict';
const workshopSamples={
  '620':[
    {id:'960000001',name:'环形实验室',author:'Portal 样例',subscribedAt:'2026-12-09T15:20:00+08:00',installed:true,art:'portal'},
    {id:'960000002',name:'协作测试：双向通道',author:'Portal 样例',subscribedAt:'2026-12-04T09:30:00+08:00',installed:true,art:'hollow'},
    {id:'960000003',name:'重力回廊',author:'Portal 样例',subscribedAt:'2026-12-10T20:10:00+08:00',installed:false,art:null},
  ],
  '105600':[{id:'960000004',name:'暮光地图',author:'Terraria 样例',subscribedAt:'2026-12-06T11:00:00+08:00',installed:true,art:'terraria'}]
};
const dlcSamples={
  '367520':[['扩展样例 A：失落遗迹','hollow'],['扩展样例 B：灰色回廊','hades'],['扩展样例 C：远岸之旅','celeste']],
  '1245620':[['扩展样例 A：远山故事','elden']]
};
const unifiedClient={current:'示例 · 当前版本',updatesBlocked:false,luaRemoved:false};
const pinnedSteamVersion='2026 年 5 月 22 日（1779486452）';
let manager=null;
// Preserve unrelated lines and CRLF; never insert a version directive into text without one.
function luaMode(text){let active=0,inactive=0;for(const line of text.split('\n')){if(/^[ \t]*setManifestid[ \t]*\(/.test(line))active++;else if(/^[ \t]*--[ \t]*setManifestid[ \t]*\(/.test(line))inactive++;}return {active,inactive};}
function luaModeLabel(mode){return mode.active&&mode.inactive?'混合':mode.active?'固定版本':mode.inactive?'自动选择':'无版本指令';}
function luaChangeMode(text,kind){return text.split('\n').map(line=>kind==='auto'?line.replace(/^([ \t]*)(?=setManifestid[ \t]*\()/,'$1-- '):line.replace(/^([ \t]*)--[ \t]*(?=setManifestid[ \t]*\()/,'$1')).join('\n');}
function demoLuaText(g){if(g.lua!==null&&g.lua!==undefined)return g.lua;return '-- 离线样例，只演示版本模式切换\nsetManifestid(900000001, "9000000000000000001")';}
function showManager(kind,trigger){
  const base=$('dialog'),g=library.get(u.detailId),dlg=$('uManager');
  if(!base.open||model.dialog?.kind!=='detail'||!g||dlg.open)return;
  manager={kind,id:g.id,search:'',sort:'newest',path:null,focus:trigger||document.activeElement};
  if(kind==='dlc')manager.draft=g.dlc.map(x=>x.included);
  if(kind==='lua-mode'){manager.original=exampleLua(g);manager.mode=luaMode(manager.original);}
  dlg.dataset.kind=kind;
  $('uManagerTitle').textContent={dlc:'DLC 管理',workshop:'创意工坊 Mod', 'lua-mode':'Lua 版本模式'}[kind];
  $('uManagerContext').textContent=g.name+' · App ID '+g.id;
  paintManager();dlg.showModal();($('uManagerSearch')||$('uLuaModeChoice')||$('uManagerClose')).focus({preventScroll:true});
}
function managerThumb(art){return `<span class="u-entry-thumb" aria-hidden="true">${art?gameArt({art,cover:''},true):ico('box')}</span>`;}
function managerRows(){
  const m=manager,g=library.get(m.id),q=m.search.trim().toLocaleLowerCase();
  if(m.kind==='dlc')return g.dlc.map((x,i)=>({i,name:dlcSamples[g.id]?.[i]?.[0]||x.name,art:dlcSamples[g.id]?.[i]?.[1]||null})).filter(x=>x.name.toLocaleLowerCase().includes(q));
  return [...(workshopSamples[g.id]||[])].filter(x=>x.name.toLocaleLowerCase().includes(q)).sort((a,b)=>(m.sort==='oldest'?1:-1)*(Date.parse(a.subscribedAt)-Date.parse(b.subscribedAt)));
}
const dateLabel=value=>value?new Intl.DateTimeFormat('zh-CN',{year:'numeric',month:'2-digit',day:'2-digit',timeZone:'Asia/Shanghai'}).format(Date.parse(value)):'时间未知';
function paintManager(){
  const m=manager,body=$('uManagerBody');
  if(m.kind==='lua-mode'){
    const current=luaModeLabel(m.mode), canChange=m.mode.active+m.mode.inactive>0;
    body.innerHTML=`<div class="u-env-note">当前模式：<strong>${current}</strong></div>${canChange?`<div class="u-mode-options"><label for="uLuaModeChoice">切换为</label><select id="uLuaModeChoice"><option value="auto" ${m.mode.active?'selected':''}>自动选择版本</option><option value="fixed" ${!m.mode.active?'selected':''}>固定到指定版本</option></select></div><p class="u-client-note">只切换现有版本指令的启用状态，不更改版本号，不下载快照。保存仅修改本次预览。</p>`:'<p class="u-client-note">当前 Lua 没有可切换的版本指令，不会新增或改写其他内容。</p>'}<div class="dialog-actions"><button class="btn" type="button" data-manager="close">取消</button><button class="btn primary" type="button" data-manager="save-mode" ${canChange?'':'disabled'}>保存模式</button></div>`;
    return;
  }
  body.innerHTML=`<div class="u-manager-tools"><label class="search-field">${ico('search')}<input type="search" id="uManagerSearch" aria-label="${m.kind==='dlc'?'搜索 DLC 名称':'搜索 Mod 名称'}" placeholder="${m.kind==='dlc'?'搜索 DLC 名称':'搜索 Mod 名称'}" autocomplete="off"></label>${m.kind==='workshop'?'<select id="uWorkshopSort" aria-label="订阅时间排序"><option value="newest">最近订阅优先</option><option value="oldest">最早订阅优先</option></select>':''}</div><div class="u-manager-list" id="uManagerList" aria-label="项目列表"></div><div class="u-manager-footer"><p id="uManagerSummary" aria-live="polite"></p>${m.kind==='dlc'?'<button class="btn primary" type="button" data-manager="save-dlc" disabled>保存选择</button>':''}</div>`;
  paintManagerRows();
}
function paintManagerRows({keepScroll=false}={}){
  const m=manager,g=library.get(m.id),rows=managerRows(),root=$('uManagerList'),top=root.scrollTop;
  const installedPath=x=>`D:\\Steam\\steamapps\\workshop\\content\\${m.id}\\${x.id}`;
  root.innerHTML=rows.length?rows.map(x=>m.kind==='dlc'?
    `<div class="u-manager-row">${managerThumb(x.art)}<span class="u-entry-name"><b>${esc(x.name)}</b><small>示例 DLC</small></span><label class="dlc-toggle"><input type="checkbox" data-dlc="${x.i}" aria-label="纳入 ${esc(x.name)}" ${m.draft[x.i]?'checked':''}> 纳入配置</label></div>`:
    `<div class="u-manager-row" data-workshop-id="${x.id}">${managerThumb(x.art)}<span class="u-entry-name"><b>${esc(x.name)}</b><small>${esc(x.author)} · 订阅 ${dateLabel(x.subscribedAt)} · ${x.installed?'已安装':'未下载'}</small></span><button class="btn" data-manager="show-path" data-id="${x.id}" aria-expanded="${m.path===x.id}" type="button" ${x.installed?'':'disabled'}>${ico('folder')}文件位置</button>${m.path===x.id?`<div class="u-path-preview"><label for="uModPath">示例文件夹（离线预览不会打开资源管理器）</label><input id="uModPath" class="input-text" type="text" readonly value="${esc(installedPath(x))}"><button class="btn" data-manager="copy-path" type="button">复制路径</button></div>`:''}</div>`).join(''):
    `<div class="u-manager-empty"><strong>${m.search?'没有匹配的项目':m.kind==='dlc'?'暂无示例 DLC':'没有创意工坊订阅样例'}</strong>${m.search?'<span>更换搜索词或清空筛选。</span>':m.kind==='workshop'?'<span>可在「传送门 2」体验订阅列表。</span>':''}</div>`;
  if(keepScroll)root.scrollTop=top;
  managerSummary(g,rows.length);
}
function managerSummary(g,len=managerRows().length){const m=manager;
  if(m.kind==='dlc'){
    $('uManagerSummary').textContent=`显示 ${len} / ${g.dlc.length} 项 · ${m.draft.filter(Boolean).length} 项纳入配置 · 示例数据`;
    $('uManagerBody').querySelector('[data-manager="save-dlc"]').disabled=!m.draft.some((x,i)=>x!==g.dlc[i].included);
  }else $('uManagerSummary').textContent=`显示 ${len} / ${workshopSamples[m.id]?.length||0} 项 · 订阅时间、图片和路径均为离线示例`;
}
function closeOnBackdrop(dialog,topmost){
  let downOutside=false;
  const outside=e=>{const r=dialog.getBoundingClientRect();return e.target===dialog&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom);};
  dialog.addEventListener('pointerdown',e=>{downOutside=e.button===0&&topmost()&&outside(e);});
  dialog.addEventListener('pointercancel',()=>{downOutside=false;});
  dialog.addEventListener('click',e=>{const dismiss=downOutside&&topmost()&&outside(e);downOutside=false;if(dismiss){e.preventDefault();e.stopImmediatePropagation();dialog.close();}});
}
function bindUnifiedManagers(){
  const dlg=$('uManager'),base=$('dialog'),root=$('uManagerBody');
  closeOnBackdrop(base,()=>!dlg.open);closeOnBackdrop(dlg,()=>dlg.open);
  $('uManagerClose').addEventListener('click',()=>dlg.close());
  dlg.addEventListener('close',()=>{if(dlg.open)return;const old=manager;manager=null;delete dlg.dataset.kind;
    if(!old||!base.open)return;
    if(old.focus?.isConnected)old.focus.focus({preventScroll:true});
    else $('inspector')?.querySelector(`[data-action="${{dlc:'manage-dlc',workshop:'manage-workshop','lua-mode':'switch-lua-mode'}[old.kind]}"]`)?.focus({preventScroll:true});});
  base.addEventListener('close',()=>{if(!base.open&&dlg.open)dlg.close();});
  root.addEventListener('input',e=>{if(e.target.id==='uManagerSearch'&&manager){manager.search=e.target.value;paintManagerRows();}});
  root.addEventListener('change',e=>{
    if(!manager)return;
    if(e.target.id==='uWorkshopSort'){manager.sort=e.target.value;paintManagerRows();}
    if(manager.kind==='dlc'&&e.target.matches('[data-dlc]')){const i=Number(e.target.dataset.dlc);manager.draft[i]=e.target.checked;managerSummary(library.get(manager.id));}
  });
  root.addEventListener('click',async e=>{
    const target=e.target.closest('[data-manager]');if(!target||!manager)return;
    const m=manager,g=library.get(m.id);
    switch(target.dataset.manager){
      case 'close':dlg.close();break;
      case 'show-path':m.path=m.path===target.dataset.id?null:target.dataset.id;paintManagerRows({keepScroll:true});root.querySelector(`[data-id="${target.dataset.id}"]`)?.focus({preventScroll:true});break;
      case 'copy-path':{const input=$('uModPath');if(!input)return;try{await navigator.clipboard.writeText(input.value);if(dlg.open&&manager===m)$('uManagerSummary').textContent='已复制示例路径。';}catch{if(dlg.open&&manager===m){input.focus();input.select();$('uManagerSummary').textContent='请按 Ctrl+C 复制所选路径。';}}break;}
      case 'save-dlc':if(g){g.dlc.forEach((x,i)=>{x.included=m.draft[i];});dlg.close();unifiedInspectorDraw();event('ok',g.name,'示例 DLC 选择已保存。');}break;
      case 'save-mode':if(g&&m.kind==='lua-mode'&&m.mode.active+m.mode.inactive>0){
        if(exampleLua(g)!==m.original){notice('配置已变化，请重新打开版本模式。');dlg.close();break;}
        const text=luaChangeMode(m.original,$('uLuaModeChoice').value);if(text!==m.original){g.lua=text;g.source='示例手动编辑';event('ok',g.name,'Lua 版本模式：'+luaModeLabel(luaMode(text))+'。快照未变化。');}dlg.close();unifiedInspectorDraw();}break;
    }
  });
}
function isClientDialog(d){return d?.kind==='client-downgrade'||d?.kind==='client-cleanup';}
function paintClientSettings(){
  const status=$('uClientState'), client=unifiedClient;
  status.textContent=`当前：${client.current} · 自动更新${client.updatesBlocked?'已禁止':'已允许'} · 内核${model.kernel?'已注入':'未注入'}`;
  for(const b of document.querySelectorAll('#uSettings [data-action="client-downgrade"], #uSettings [data-action="client-cleanup"]'))b.disabled=Boolean(model.busy);
}
function clientRows(d){
  const clean=d.kind==='client-cleanup',client=unifiedClient;
  const check=()=>[[
    '当前客户端',esc(client.current),clean?'保持当前版本，不回退客户端':esc(pinnedSteamVersion)
  ],[
    '自动更新',client.updatesBlocked?'已禁止':'已允许',clean?'恢复自动更新':'禁止自动更新'
  ],[
    '内核',model.kernel?'已注入':'未注入',clean?'解除 Unlock 的内核注入':'保持现有设置'
  ],[
    'Lua 配置',client.luaRemoved?'已移除示例配置':'保留现有配置',!clean||d.keepLua?'保留现有配置':'移除 Unlock 管理的 Lua'
  ]];
  return check();
}
function paintClientDialog({restore=null}={}){
  const d=model.dialog;if(!isClientDialog(d))return;
  const clean=d.kind==='client-cleanup';
  $('dialogTitle').textContent=clean?'净化 Steam':'回退 Steam 客户端并禁止自动更新';
  const summary=d.done?(clean?`净化完成：已解除示例内核注入并恢复自动更新；${d.keepLua?'Lua 已保留。':'已移除示例 Lua 配置。'}`:'回退完成：示例客户端已固定到目标版本，自动更新已禁止。'):d.running?'正在应用示例操作…':'离线演示：不修改真实 Steam。';
  $('dialogBody').innerHTML=`${d.done?`<div class="u-env-note" role="status">${ico('check')} ${summary}</div>`:''}${table(d.done?['项目','当前状态']:['项目','当前','确认后'],d.done?clientRows(d).map(row=>row.slice(0,2)):clientRows(d))}${clean&&!d.done?`<label class="u-keep-lua"><input type="checkbox" id="uKeepLua" ${d.keepLua?'checked':''} ${d.running?'disabled':''}> 保留 Lua 配置</label>`:''}${!d.done?`<p class="u-client-note" role="status">${d.error?esc(d.error):summary}${clean&&!d.keepLua?' 取消保留后，确认净化会移除 Unlock 管理的 Lua 配置；库记录和快照不会被删除。':''}</p>`:''}<div class="dialog-actions">${btn(d.running||d.done?'关闭':'取消','close-dialog')}${d.done?'':btn(d.running?'正在处理…':clean?'确认净化':'确认回退并冻结','confirm-client-change',{primary:true,extra:d.running||model.busy?'disabled':''})}</div>`;
  if(restore==='keep')$('uKeepLua')?.focus({preventScroll:true});
}
function updateKeepLua(e){
  if(e.target.id!=='uKeepLua'||model.dialog?.kind!=='client-cleanup'||model.dialog.running)return;
  model.dialog.keepLua=e.target.checked;paintClientDialog({restore:'keep'});
}
function confirmClientChange(){
  const d=model.dialog;if(!isClientDialog(d)||d.running||d.done||model.busy)return;
  const clean=d.kind==='client-cleanup',keepLua=d.keepLua;
  d.running=true;paintClientDialog();$('closeDialog').focus({preventScroll:true});
  work(clean?'净化 Steam':'回退 Steam 并禁止自动更新','Steam 客户端',()=>{
    if(clean){
      model.kernel=false;unifiedClient.updatesBlocked=false;
      if(!keepLua){unifiedClient.luaRemoved=true;for(const g of library.values()){g.lua='';g.source='已移除示例 Lua';}}
    }else{unifiedClient.current=pinnedSteamVersion;unifiedClient.updatesBlocked=true;}
    d.running=false;d.done=true;renderSetup();paintEnvironment();paintClientSettings();
    event('ok','Steam 客户端',clean?'已净化示例 Steam，恢复自动更新；'+(keepLua?'已保留 Lua。':'已移除示例 Lua。'):'已回退示例 Steam 至 2026 年 5 月版本，并禁止自动更新。');
  });
}
