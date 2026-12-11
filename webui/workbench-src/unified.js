'use strict';
const u={page:'lib',limit:24,shown:0,view:'grid',preferred:null,libScroll:0,rows:[],search:null,detailId:null,modal:null};
const pages={lib:['uLibrary','游戏库'],tools:['uTools','工具'],settings:['uSettings','设置']};
function seedUnified(){
  const stems=['北境','雾港','星环','旧城','赤沙','深空','群岛','边境','暮谷','海崖','长夜','浮岛','寒原','灰塔','静海','远岸','白桦','岩湾'];
  const kinds=['远征','工坊','档案','列车','航线','回声','信标','营地','巡游','地图','哨站','遗迹','电台'];
  for(let i=0;i<234;i++){const g=make(String(90000000+i),stems[i%18]+kinds[Math.floor(i/18)],'','portal','虚构样本','测试样本 sample',i%4!==0,30+i%23,30+i%23+(i%6===0?1:0));g.updated=-i-1;g.synthetic=true;library.set(g.id,g);}
}
function uButton(text,action,extra=''){return `<button type="button" class="btn" data-action="${action}" ${extra}>${text}</button>`;}
function uGo(page,{focus=true}={}){
  if(!pages[page])return;
  if(u.page==='lib'&&page!=='lib')u.libScroll=$('main').scrollTop;
  const changed=u.page!==page;u.page=page;
  for(const [key,[id]] of Object.entries(pages))$(id).hidden=key!==page;
  document.querySelectorAll('.u-nav button').forEach(b=>b.dataset.action==='page-'+page?b.setAttribute('aria-current','page'):b.removeAttribute('aria-current'));
  $('uCrumb').textContent=pages[page][1];
  if(page==='lib'&&u.shown===0)unifiedRenderList();if(page==='settings'){paintEnvironment();paintClientSettings();}
  if(changed)$('main').scrollTop=page==='lib'?u.libScroll:0;syncRail({anchor:false});
  if(focus){const node=$(pages[page][0]).querySelector('h1');node.tabIndex=-1;node.focus({preventScroll:true});}
}
function rowsForLibrary(){
  const term=$('librarySearch').value.trim().toLowerCase(),filter=$('uFilter').value,sort=$('uSort').value;
  return [...library.values()].filter(g=>matches(g,term)&&(filter==='all'||(filter==='review'?needsUpdate(g):filter==='installed'?g.installed:!g.installed)))
    .sort((a,b)=>sort==='name'?a.name.localeCompare(b.name,'zh-CN')||+a.id-+b.id:sort==='id'?+a.id-+b.id:b.updated-a.updated||+a.id-+b.id);
}
function sampleCover(){return `<span class="u-placeholder" title="虚构测试条目">${ico('gamepad')}<span>示例游戏</span></span>`;}
function cardMarkup(g){const status=needsUpdate(g)?'快照待核对':g.installed?'已安装':'未安装';return `<button class="u-game" type="button" data-game="${g.id}" ${g.id===model.id?'aria-current="true"':''}><span class="u-preview-art" aria-hidden="true">${g.synthetic?sampleCover():gameArt(g)}</span><span class="u-game-info"><span><b>${esc(g.name)}</b><small>${status} · ${g.id}</small></span><span class="u-game-state ${needsUpdate(g)?'attention':''}">${ico(needsUpdate(g)?'warning':g.installed?'check':'minus')}</span></span></button>`;}
function updateLibraryCount(){
  const records=[...library.values()];$('uNavCount').textContent=records.length;
  $('uLibrarySummary').textContent=`${records.length} 款 · ${records.filter(needsUpdate).length} 款待核对 · 含 ${records.filter(x=>x.synthetic).length} 款虚构测试条目`;
  $('uResults').textContent=u.rows.length?`已显示 ${u.shown} / ${u.rows.length} 款${u.shown===u.rows.length?' · 已全部加载':''}`:'没有匹配的游戏';$('uMore').hidden=u.shown>=u.rows.length;
}
function unifiedRenderList({reset=false}={}){
  if(reset)u.shown=0;
  const node=$('gameList');u.rows=rowsForLibrary();u.shown=Math.min(u.rows.length,Math.max(u.shown,u.limit));
  for(const b of document.querySelectorAll('.u-view button'))b.setAttribute('aria-pressed',String(b.dataset.action===u.view+'-view'));
  node.classList.toggle('is-list',u.view==='list');node.innerHTML=u.shown?u.rows.slice(0,u.shown).map(cardMarkup).join(''):`<div class="u-empty">${ico('search')}<strong>没有符合条件的游戏</strong>${uButton('清除筛选','clear-filter')}</div>`;updateLibraryCount();
}
function appendLibrary(){if(u.page!=='lib'||u.shown>=u.rows.length)return;const from=u.shown;u.shown=Math.min(u.shown+u.limit,u.rows.length);$('gameList').insertAdjacentHTML('beforeend',u.rows.slice(from,u.shown).map(cardMarkup).join(''));updateLibraryCount();}
function refreshGameCards(){
  // Detail mutations can change the active filter. Preserve the rendered depth and scroll.
  const main=$('main'),top=main.scrollTop;unifiedRenderList();if(u.page==='lib')main.scrollTop=top;
}
function unifiedPick(id){
  if(!library.has(id))return;model.id=id;u.preferred=id;u.detailId=id;
  $('gameList').querySelector('[aria-current=true]')?.removeAttribute('aria-current');$('gameList').querySelector(`[data-game="${id}"]`)?.setAttribute('aria-current','true');
  open('detail',{id});
}
function unifiedInspectorDraw(){const g=library.get(u.detailId);if(g&&model.dialog?.kind==='detail'){
  const current=document.activeElement,action=$('inspector')?.contains(current)?current.dataset.action:null;const scroll=$('dialogBody').scrollTop;
  paintDetail(g);$('dialogBody').scrollTop=scroll;if(action)$('inspector').querySelector(`[data-action="${action}"]:not(:disabled)`)?.focus({preventScroll:true});
}}
function paintDetail(g){$('dialogTitle').textContent='游戏详情';$('dialogBody').innerHTML=`<div id="inspector">${unifiedInspector(g)}</div>`;}
function paintEnvironment(){
  $('uEnvironment').innerHTML=`<div class="u-tool-rows"><div>${ico('folder')}<div><b>Steam 路径</b><small>${model.steam?'已检测（离线示例）':'未检测'}</small></div>${uButton('检测','detect-steam')}</div><div>${ico('box')}<div><b>内核</b><small>${model.kernel?'已就绪（模拟）':'待配置'}</small></div>${uButton(model.kernel?'重新检查':'模拟配置','kernel')}</div><div>${ico('activity')}<div><b>ManifestHub Key</b><small>${keyText()}</small></div>${uButton('验证 Key','key')}</div></div>${u.search?.rows.length&&!u.search.finished&&u.search.resume?`<div class="u-env-note">搜索结果已保留。${uButton('返回添加','resume-add')}</div>`:''}`;
}
function validateSearchInput(value){
  const q=value.trim();if(!q||q.length>180)return {error:'请输入不超过 180 字符的游戏名称、App ID 或商店链接。'};
  if(/^\d+$/.test(q)){if(!/^[1-9]\d{0,9}$/.test(q)||Number(q)>4294967295)return {error:'App ID 格式无效。'};return {query:q,id:q};}
  if(/[:/\\]|^www\./i.test(q)){
    try{const url=new URL(q),id=url.pathname.match(/^\/app\/([1-9]\d{0,9})(?:\/[^/]+)?\/?$/)?.[1];
      if(url.origin!=='https://store.steampowered.com'||url.username||url.password||!id||Number(id)>4294967295)throw Error('invalid');return {query:id,id};
    }catch{return {error:'只接受 Steam 官方 HTTPS 商店游戏链接，例如 https://store.steampowered.com/app/105600/。'};}
  }
  return {query:q};
}
function validatedCandidates(results,request){
  const seen=new Set();return results.filter(g=>{
    const entry=catalog.find(item=>item.id===g?.id);
    if(!entry||typeof g.name!=='string'||g.name!==entry.name||!g.name.trim()||!/^[1-9]\d{0,9}$/.test(g.id)||Number(g.id)>4294967295||(request.id&&request.id!==g.id)||seen.has(g.id))return false;
    seen.add(g.id);return true;
  }).map(g=>({id:g.id,name:g.name}));
}
function defaultSearch(){return {term:'',rows:[],loading:false,picked:null,request:null,error:'',adding:false,resume:false,finished:false};}
function paintSearchModal({restore=null}={}){
  const s=u.search??=defaultSearch(),chosen=s.rows.find(g=>g.id===s.picked),existing=chosen&&library.has(chosen.id),body=$('dialogBody');
  $('dialogTitle').textContent='添加游戏';
  body.innerHTML=`<form id="globalSearch" class="u-search-form"><label class="search-field">${ico('search')}<input id="searchGame" type="search" maxlength="180" autocomplete="off" placeholder="名称、App ID 或 Steam 商店链接" aria-label="搜索游戏" value="${esc(s.term)}" ${s.adding?'disabled':''} required></label><button type="submit" class="btn primary" ${s.adding?'disabled':''}>${ico('search')}搜索</button></form>
    <div id="uSearchResults" aria-live="polite">${s.loading?`<div class="u-env-note u-busy">${ico('loader')} 正在搜索示例库…</div>`:s.error?`<div class="u-env-note u-note-warn">${ico('warning')} ${esc(s.error)}</div>`:s.request&&!s.rows.length?'<div class="u-empty"><strong>没有找到匹配的游戏</strong><span>可尝试「泰拉瑞亚」或 105600。</span></div>':s.rows.length?`<p class="u-source-caption">离线示例目录 · 已校验当前结果的 App ID。真实来源尚未接入。</p><div class="u-candidates" role="group" aria-label="搜索结果">${s.rows.map(g=>`<button class="u-candidate" data-action="pick-candidate" data-id="${g.id}" aria-pressed="${g.id===s.picked}" ${s.adding?'disabled':''} type="button">${ico(g.id===s.picked?'check':'gamepad')}<span><b>${esc(g.name)}</b><small>App ID ${g.id}${library.has(g.id)?' · 已入库':''}</small></span></button>`).join('')}</div>`:'<p class="u-source-caption">搜索后请先选中一项，再确认入库。</p>'}</div>
    ${chosen?`<div class="u-env-note">已选：<strong>${esc(chosen.name)}</strong><span class="mono">App ID ${chosen.id}</span></div>${!existing&&!ready()?`<div class="u-env-note u-note-warn">先完成环境配置，之后会回到这条结果。${uButton('继续配置','setup-for-add')}</div>`:''}`:''}
    <div class="dialog-actions">${uButton(s.adding?'后台继续':'取消','close-dialog')}${btn(s.adding?'正在入库…':existing?'打开已入库游戏':'确认入库','add-selected',{primary:true,extra:!chosen||!existing&&(!ready()||model.busy)||s.loading?'disabled':''})}</div>`;
  if(restore==='query'){$('searchGame').focus({preventScroll:true});}
  if(restore==='candidate')body.querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
}
function runCandidateSearch(form){
  if(u.search?.adding)return;const term=form.querySelector('input').value, request=validateSearchInput(term);const s={...defaultSearch(),term};u.search=s;
  if(request.error){s.error=request.error;paintSearchModal({restore:'query'});return;}
  s.loading=true;s.request=request;paintSearchModal({restore:'query'});
  setTimeout(()=>{if(u.search!==s)return;s.rows=validatedCandidates(searchCatalog(request.query),request);s.loading=false;if(model.dialog?.kind==='add-games'){const restore=document.activeElement?.id==='searchGame'?'query':null;paintSearchModal({restore});}},160);
}
function bindUnified(){
  seedUnified();bindUnifiedInteractions();bindUnifiedManagers();const reset=()=>{u.libScroll=0;unifiedRenderList({reset:true});$('main').scrollTop=0;syncRail({anchor:false});};
  $('librarySearch').addEventListener('input',reset);$('uFilter').addEventListener('change',reset);$('uSort').addEventListener('change',reset);
  $('main').addEventListener('scroll',()=>{if(u.page!=='lib'||$('dialog').open)return;const node=$('main');if(performance.now()>ux.guard)syncRail();if(node.scrollHeight-node.scrollTop-node.clientHeight<110)appendLibrary();},{passive:true});
  $('librarySearch').addEventListener('keydown',e=>{if(e.key==='ArrowDown'){const first=$('gameList').querySelector('button');if(first){e.preventDefault();first.focus();}}});
  $('gameList').addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(e.key))return;let all=[...$('gameList').querySelectorAll('[data-game]')];const i=all.indexOf(document.activeElement);if(i<0)return;const cols=getComputedStyle($('gameList')).gridTemplateColumns.split(/\s+/).length||1;const delta={ArrowLeft:-1,ArrowRight:1,ArrowUp:-cols,ArrowDown:cols};e.preventDefault();if(i+delta[e.key]>=all.length){appendLibrary();all=[...$('gameList').querySelectorAll('[data-game]')];}all[e.key==='Home'?0:e.key==='End'?all.length-1:Math.max(0,Math.min(all.length-1,i+delta[e.key]))]?.focus();});
  $('dialogBody').addEventListener('input',e=>{
    if(e.target.id!=='searchGame'||u.search?.adding)return;
    const value=e.target.value;if(value===u.search?.term)return;
    u.search={...defaultSearch(),term:value};
    // Replace stale candidates immediately, but keep the active typing field and caret.
    $('uSearchResults').innerHTML='<p class="u-source-caption">按 Enter 或点击搜索更新结果。</p>';
    $('dialogBody').querySelectorAll('.u-env-note').forEach(x=>x.remove());
    const confirm=$('dialogBody').querySelector('[data-action="add-selected"]');confirm.disabled=true;confirm.textContent='确认入库';
  });
  $('dialogBody').addEventListener('change',updateKeepLua);
  $('dialogBody').addEventListener('submit',e=>{if(e.target.id==='globalSearch'){e.preventDefault();runCandidateSearch(e.target);}});
  document.addEventListener('keydown',e=>{if($('dialog').open||!(e.ctrlKey||e.metaKey))return;const key=e.key.toLowerCase();if(!['k','f','j'].includes(key))return;e.preventDefault();if(key==='j')showMonitor(!model.dock);else if(key==='f'){uGo('lib',{focus:false});$('librarySearch').focus();$('librarySearch').select();}else uAction('quick-add');});
}
function uAction(name,b){
  if(name.startsWith('page-')){uGo(name.slice(5));return true;}
  if(name==='quick-add'||name==='resume-add'){u.search??=defaultSearch();if(u.search.finished)u.search=defaultSearch();open('add-games');return true;}
  if(name==='setup-for-add'){u.search.resume=true;$('dialog').close();uGo('settings');return true;}
  if(name==='pick-candidate'){if(u.search&&!u.search.adding&&u.search.rows.some(g=>g.id===b.dataset.id)){u.search.picked=b.dataset.id;paintSearchModal({restore:'candidate'});}return true;}
  if(name==='add-selected'){
    const s=u.search,g=s?.rows.find(item=>item.id===s.picked);if(!g||s.adding||s.loading)return true;
    if(library.has(g.id)){uGo('lib',{focus:false});unifiedPick(g.id);return true;}
    if(!ready()||model.busy||!validatedCandidates([g],s.request).length)return true;
    s.adding=true;paintSearchModal();$('closeDialog').focus({preventScroll:true});
    work('准备并添加游戏',g.name,()=>{s.adding=false;const result=addToLibrary(g.id);if(!result){s.error='环境状态发生变化，未入库。';event('error','游戏库',s.error);return;}
      s.finished=true;refreshGameCards();if(model.dialog?.kind==='add-games'&&u.search===s){uGo('lib',{focus:false});unifiedPick(g.id);}event('ok',g.name,'已添加到游戏库。');});return true;
  }
  if(name==='grid-view'||name==='list-view'){const current=$('main').scrollTop;u.view=name.slice(0,-5);unifiedRenderList();$('main').scrollTop=current;return true;}
  if(name==='load-more'){const n=u.shown;appendLibrary();$('gameList').children[n]?.focus();return true;}
  if(name==='clear-filter'){$('librarySearch').value='';$('uFilter').value='all';u.libScroll=0;unifiedRenderList({reset:true});$('librarySearch').focus();return true;}
  if(name==='setup'){uGo('settings');return true;}
  if(['manage-dlc','manage-workshop','switch-lua-mode'].includes(name)){showManager({'manage-dlc':'dlc','manage-workshop':'workshop','switch-lua-mode':'lua-mode'}[name],b);return true;}
  if(name==='client-downgrade'||name==='client-cleanup'){open(name,{keepLua:true,running:false,done:false});return true;}
  if(name==='confirm-client-change'){confirmClientChange();return true;}
  if(name==='back-game'){if(u.detailId)open('detail',{id:u.detailId});return true;}
  if(name==='detail-done'){refreshGameCards();if(u.detailId)open('detail',{id:u.detailId});else $('dialog').close();return true;}
  if(name==='pin-rail'){toggleRailPin();return true;}
  if(name==='detect-steam'||name==='kernel'){if(name==='detect-steam')model.steam=true;else model.kernel=true;event('ok','环境',name==='kernel'?'示例内核就绪。':'检测到示例 Steam 路径。');renderSetup();paintEnvironment();paintClientSettings();$('uEnvironment').querySelector('button')?.focus();return true;}
  return false;
}
function uModalContent(d){
  if(isClientDialog(d)){paintClientDialog();return true;}
  if(d.kind==='add-games'){paintSearchModal();return true;}
  if(d.kind==='detail'){const g=library.get(d.id);if(g)paintDetail(g);return true;}
  return false;
}
function unifiedModalClosed(){const id=u.detailId;u.detailId=null;if(id){const b=$('gameList').querySelector(`[data-game="${id}"]`);if(b&&u.page==='lib'){b.focus({preventScroll:true});return true;}}return false;}
