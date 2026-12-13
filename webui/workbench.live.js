'use strict';
// Loaded only by the real workbench. No sample records or simulated mutations.
const live={health:null,loading:true,error:''};
async function liveApi(path,body){
  const response=await fetch('/api/'+path,body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const data=await response.json();if(!response.ok||data?.error||data?.ok===false)throw new Error(data?.error||data?.msg||data?.steps?.join('；')||`请求失败（${response.status}）`);return data;
}
function localCover(path,id){return path===`/api/cover/${id}.jpg`?path:'';}
function liveGame(row){const id=String(row.appid||'');return {id,name:row.name||'App ID '+id,cover:'',image:localCover(row.cover,id),aliases:'',installed:!!row.installed,local:null,liveAttention:!!row.attention,updated:Number(row.mtime)||0,buildid:String(row.buildid||''),manifests:Number(row.manifests)||0,source:row.lua?'本地配置':'无 Lua 配置',note:String(row.status_note||''),dlc:[],lua:null,serverMode:row.mode};}
async function liveLibrary(){
  const rows=await liveApi('list');if(!Array.isArray(rows))throw Error('游戏库数据异常');const next=new Map();
  for(const r of rows){const g=liveGame(r);if(/^[1-9]\d{0,9}$/.test(g.id))next.set(g.id,g);}
  library.clear();for(const [id,g] of next)library.set(id,g);live.loading=false;live.error='';refreshGameCards();
}
async function liveHealth(){const h=await liveApi('health');live.health=h;model.steam=h.steam_ok===true;model.kernel=h.kernel?.ready===true;model.key=h.key?.valid===true?'valid':h.key?.has_key?'error':'unset';
  unifiedClient.current=h.client?.current_built||h.client?.current||'未检测到版本';unifiedClient.updatesBlocked=h.kernel?.cfg===true;
  renderSetup();paintEnvironment();paintClientSettings();renderInspector();if(model.dialog?.kind==='add-games')paintSearchModal();refreshWatchState();}
async function startLive(){
  const checks=await Promise.allSettled([liveLibrary(),liveHealth()]);
  for(const [i,result] of checks.entries())if(result.status==='rejected'){
    if(i===0){live.loading=false;live.error=result.reason.message;refreshGameCards();}
    event('error',i===0?'游戏库':'Steam 环境',result.reason.message);
  }
}
function liveStep(label,subject,fn){
  if(model.busy){notice('已有任务正在处理。');return;}
  model.busy={label,subject};event('info',subject,'开始：'+label);renderInspector();paintClientSettings();
  Promise.resolve().then(fn).catch(err=>event('error',subject,err.message)).finally(()=>{
    model.busy=null;renderInspector();paintClientSettings();renderMonitor();
    if(model.dialog?.kind==='add-games')paintSearchModal();
    if(model.dialog?.kind==='key-live')paintLiveKey();
    if(isClientDialog(model.dialog))paintClientDialog();
  });
}
async function liveJob(path,payload){
  const ticket=await liveApi(path,payload);if(!/^[a-f0-9]{12}$/i.test(String(ticket.job)))throw Error('后台未返回有效任务编号。');
  let cursor=0,failures=0;const until=Date.now()+20*60*1000;
  while(Date.now()<until){
    await new Promise(resolve=>setTimeout(resolve,800));let row;
    try{row=await liveApi('job?id='+encodeURIComponent(ticket.job));failures=0;}
    catch(error){if(++failures>=3)throw Error('无法读取后台任务。任务可能仍在运行，请先检查再重试。');continue;}
    const log=Array.isArray(row.log)?row.log:[];for(const text of log.slice(cursor))event('info',model.busy.subject,String(text));cursor=log.length;
    if(row.state==='running')continue;
    if(row.state!=='done'&&row.state!=='partial')throw Error(row.error||'后台任务未完成。');return row;
  }throw Error('等待超时，后台任务可能仍在运行。');
}
async function runLiveSearch(form){
  if(u.search?.adding)return;const term=form.querySelector('input').value,request=validateSearchInput(term),s={...defaultSearch(),term};u.search=s;
  if(request.error){s.error=request.error;paintSearchModal({restore:'query'});return;}
  s.loading=true;s.request=request;paintSearchModal({restore:'query'});
  try{const r=await liveApi('search?q='+encodeURIComponent(request.query));if(!Array.isArray(r.results))throw Error('商店搜索结果格式异常。');
    const seen=new Set();s.rows=r.results.flatMap(g=>{const id=String(g.appid??''),name=typeof g.name==='string'?g.name.trim():'';
      if(!/^[1-9]\d{0,9}$/.test(id)||Number(id)>4294967295||!name||seen.has(id)||(request.id&&request.id!==id))return [];
      seen.add(id);return [{id,name,verified:name!=='App ID '+id}];});
  }catch(err){s.error=err.message;}
  finally{s.loading=false;if(u.search===s&&model.dialog?.kind==='add-games')paintSearchModal({restore:document.activeElement?.id==='searchGame'?'query':null});}
}
function paintLiveKey(){
  $('dialogTitle').textContent='ManifestHub Key';$('dialogBody').innerHTML=`<p class="u-client-note">当前状态：${keyText()}。Key 仅保存到本地服务。</p><form id="uLiveKeyForm"><label for="uRealKey">API Key</label><div class="u-key-row"><input type="password" id="uRealKey" class="input-text" required maxlength="76" pattern="[0-9a-fA-F]{76}" autocomplete="off" ${model.busy?'disabled':''}><a class="text-link" href="https://manifesthub2.filegear-sg.me/" target="_blank" rel="noopener noreferrer">没有 Key？到 ManifestHub 免费获取</a></div><div class="dialog-actions"><button class="btn primary" type="submit" ${model.busy?'disabled':''}>验证并保存</button></div></form>`;}
function liveFolderForm(){
  $('dialogTitle').textContent='设置 Steam 目录';$('dialogBody').innerHTML=`<form id="uLivePathForm"><label for="uRealPath">包含 steam.exe 的安装文件夹</label><input class="input-text" type="text" id="uRealPath" required value="${esc(live.health?.steam_dir||'')}"><div class="dialog-actions"><button class="btn primary" type="submit">保存目录</button></div></form>`;}
let _importInput = null;
function pickImport(){
  if(!_importInput){
    _importInput = document.createElement('input');
    _importInput.type = 'file';
    _importInput.accept = '.zip,.lua';
    _importInput.style.display = 'none';
    _importInput.addEventListener('change', () => {
      const file = _importInput.files && _importInput.files[0];
      _importInput.value = '';
      if (file) importFile(file);
    });
    document.body.appendChild(_importInput);
  }
  _importInput.click();
}

async function importFile(file){
  if (model.busy) { notice('有任务在运行，等它结束再导入。'); return; }
  if (file.size > 64 * 1024 * 1024) { notice('文件超过 64 MB，导入不了。'); return; }
  try {
    const resp = await fetch('/api/import?name=' + encodeURIComponent(file.name), {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: file
    });
    const data = await resp.json().catch(() => ({ error: '返回的不是 JSON（HTTP ' + resp.status + '）' }));
    if (!resp.ok || data.error) { notice(data.error || ('导入失败：HTTP ' + resp.status)); return; }
    const lines = [];
    for (const x of data.lua || []) lines.push((x.changed ? '写入' : '未变') + ' lua ' + x.appid);
    for (const x of data.manifests || []) lines.push((x.changed ? '写入' : '未变') + ' 清单 ' + x.name);
    notice(data.message || ('已导入 ' + lines.length + ' 项'));
    if (lines.length) event('info', '导入', lines.slice(0, 6).join('\n'));
    if (data.skipped && data.skipped.length) event('warn', '导入', '跳过：' + data.skipped.slice(0, 5).join('、'));
    await liveLibrary();
  } catch (err) {
    notice('导入失败：' + (err && err.message ? err.message : err));
  }
}

function liveAction(name,b){
  if(name==='import-file'){pickImport();return true;}
  if(name==='live-reload'){live.loading=true;live.error='';refreshGameCards();startLive();return true;}
  if(name==='key'){open('key-live');return true;}
  if(name==='detect-steam'){open('path-live');return true;}
  if(name==='kernel'){
    const h=live.health;if(!h?.steam_ok){notice('先选择有效的 Steam 安装目录。');return true;}
    open('kernel-live');return true;
  }
  if(name==='install-live-kernel'){liveStep('安装或修复内核','Steam 环境',async()=>{const r=await liveApi('install-kernel',{write_cfg:false,close_steam:false});for(const line of r.steps||[])event('info','Steam 环境',line);await liveHealth();if(model.dialog?.kind==='kernel-live')$('dialog').close();event('ok','Steam 环境','内核状态已刷新。');});return true;}
  if(name==='add-selected'){
    const s=u.search,g=s?.rows.find(x=>x.id===s.picked);if(!g||s.adding||s.loading)return true;
    if(library.has(g.id)){uGo('lib',{focus:false});unifiedPick(g.id);return true;}
    if(!ready()||model.busy||!g.verified)return true;
    s.adding=true;paintSearchModal();liveStep('准备游戏',g.name,async()=>{try{const result=await liveJob('unlock',{target:g.id});await liveLibrary();s.finished=true;if(library.has(g.id)&&model.dialog?.kind==='add-games'&&u.search===s){uGo('lib',{focus:false});unifiedPick(g.id);}event(result.state==='partial'?'warn':'ok',g.name,result.state==='partial'?'部分内容未准备，请查看日志。':'游戏准备任务已完成。');}finally{s.adding=false;}});return true;
  }
  if(name==='check-hub'){
    const g=library.get(u.detailId);if(!g)return true;
    open('snapshot-live',{id:g.id,loading:true});
    liveStep('比对版本',g.name,async()=>{
      try{
        const r=await liveApi('snapshot-check?appid='+g.id);
        if(model.dialog?.kind==='snapshot-live'&&model.dialog.id===g.id){model.dialog.loading=false;model.dialog.result=r;paintLiveSnapshot();}
        event(r.state==='current'?'ok':r.state==='update'?'warn':'info',g.name,r.message);
      }catch(err){
        if(model.dialog?.kind==='snapshot-live'&&model.dialog.id===g.id){model.dialog.loading=false;model.dialog.error=err.message;paintLiveSnapshot();}
        throw err;
      }
    });
    return true;
  }
  if(name==='open-hub-live'){
    const id=model.dialog?.id||u.detailId,g=library.get(id);if(!g)return true;
    open('hub-live',{id:g.id});return true;
  }
  if(name==='community'){
    const id=model.dialog?.id||u.detailId,g=library.get(id);if(!g)return true;
    open('community-live',{id:g.id,loading:true});
    liveStep('查询社区候选',g.name,async()=>{
      try{
        const r=await liveApi('community/search',{appid:g.id});
        if(model.dialog?.kind==='community-live'&&model.dialog.id===g.id){model.dialog.loading=false;model.dialog.rows=r.results||[];model.dialog.message=r.message||'';paintLiveCommunity();}
        event('info',g.name,'社区候选：'+(r.found||0)+' 个来源命中。');
      }catch(err){
        if(model.dialog?.kind==='community-live'&&model.dialog.id===g.id){model.dialog.loading=false;model.dialog.error=err.message;paintLiveCommunity();}
        throw err;
      }
    });
    return true;
  }
  if(name==='community-preview'){
    const d=model.dialog;if(d?.kind!=='community-live'||!b?.dataset?.token||model.busy)return true;
    d.token=b.dataset.token;
    liveStep('预检社区候选',library.get(d.id)?.name||'社区候选',async()=>{
      const plan=await liveApi('package/community',{candidate:d.token});
      if(!plan.token)throw Error('预检没有返回可应用的结果。');
      if(model.dialog===d){d.plan=plan;paintLiveCommunity();}
    });
    return true;
  }
  if(name==='community-apply'){
    const d=model.dialog;if(d?.kind!=='community-live'||!d.plan?.token||model.busy)return true;
    const g=library.get(d.id);
    liveStep('应用社区候选',g?.name||'社区候选',async()=>{
      const res=await liveApi('package/apply',{token:d.plan.token,replace:true});
      await liveLibrary();
      if(model.dialog===d)open('detail',{id:d.id});
      event('ok',g?.name||'社区候选',res.message||'社区候选已应用。');
    });
    return true;
  }
  if(name==='community-back'){
    const d=model.dialog;if(d?.kind!=='community-live')return true;
    open('community-live',{id:d.id,rows:d.rows||[],message:d.message||''});
    return true;
  }
  if(name==='confirm-live-hub'){
    const g=library.get(model.dialog?.id);if(!g||!canHub()||model.busy)return true;
    liveStep('更新游戏配置',g.name,async()=>{const job=await liveJob('unlock',{target:g.id});await liveLibrary();if(model.dialog?.kind==='hub-live'&&u.detailId===g.id)open('detail',{id:g.id});event(job.state==='done'?'ok':'warn',g.name,job.state==='done'?'更新任务已完成。':'更新不完整，请查看日志。');});return true;
  }
  if(['lua','switch-lua-mode'].includes(name)){
    const id=u.detailId,g=library.get(id);if(!g)return true;
    const trigger=b,rev=generation;
    liveStep('读取 Lua',g.name,async()=>{const x=await liveApi('lua-read?appid='+id);if(generation!==rev||u.detailId!==id||!$('dialog').open)return;
      g.lua=x.text;g.expectedLua=x.text;if(name==='lua')open('lua',{id});else showManager('lua-mode',trigger);});return true;
  }
  if(name==='save-lua'){saveLiveLua(model.dialog?.id,$('luaText').value);return true;}
  if(name==='apply-lua'){
    const d=model.dialog;if(!d?.preview||!d.id)return true;
    liveStep('检查并替换 Lua',library.get(d.id)?.name||'Lua',async()=>{
      const bytes=new TextEncoder().encode(d.text);let raw='';for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
      const plan=await liveApi('package/preview',{appid:d.id,data:btoa(raw),filename:d.id+'.lua'});
      if(!plan.token)throw Error('预检没有返回可应用的结果。');
      if(model.dialog!==d)throw Error('窗口已关闭，未应用预检结果。');
      const res=await liveApi('package/apply',{token:plan.token,replace:true});await liveLibrary();if(model.dialog===d&&u.detailId===d.id)open('detail',{id:d.id});event('ok','Lua',res.message||'配置已替换。');
    });return true;
  }
  if(name==='client-cleanup'){
    if(model.busy)return true;
    open('cleanup-live',{keepLua:true,loading:true});
    loadCleanupPlan();
    return true;
  }
  if(name==='load-cleanup-plan'){if(model.dialog?.kind==='cleanup-live'&&!model.dialog.running)loadCleanupPlan();return true;}
  if(name==='confirm-live-cleanup'){
    const d=model.dialog;if(d?.kind!=='cleanup-live'||d.running||d.done||model.busy)return true;
    d.running=true;d.error='';paintLiveCleanup();
    liveStep('净化 Steam','Steam 客户端',async()=>{
      try{
        const r=await liveApi('client-cleanup',{keep_lua:d.keepLua});
        d.running=false;d.done=true;d.steps=r.steps||[];
        await liveHealth();paintLiveCleanup();
        event('ok','Steam 客户端','净化完成，Steam 客户端自动更新已恢复。');
      }catch(err){d.running=false;d.error=err.message;await loadCleanupPlan(true);throw err;}
    });
    return true;
  }
  if(name==='confirm-client-change'){
    const d=model.dialog;if(d?.kind!=='client-downgrade'||d.running||d.done||model.busy)return true;
    d.error='';d.running=true;paintClientDialog();liveStep('回退 Steam 客户端','Steam 客户端',async()=>{try{const job=await liveJob('client-downgrade',{});await liveHealth();d.done=job.state==='done';event(d.done?'ok':'warn','Steam 客户端',d.done?'已回退并禁止自动更新。':job.error||'回退后未能禁止自动更新。');if(!d.done)d.error=job.error||'客户端已覆盖，但没有成功冻结。';}catch(error){d.error=error.message;try{await liveHealth();}catch{}throw error;}finally{d.running=false;}});return true;
  }
  if(name==='open-watch'){open('watch-live',{loading:true,status:null,error:''});loadLiveWatch(model.dialog);return true;}
  if(name==='refresh-watch'){const d=model.dialog;if(d?.kind!=='watch-live')return true;d.loading=true;paintLiveWatch();loadLiveWatch(d);return true;}
  if(name==='toggle-watch'){
    const d=model.dialog;if(d?.kind!=='watch-live'||!d.status||d.loading)return true;
    (async()=>{try{const r=await liveApi('workshop-watch',{enabled:!d.status.enabled});if(model.dialog===d){d.status=r;d.error='';paintLiveWatch();}refreshWatchState(true);event('info','工坊修补',r.enabled?'已开启自动补清单。':'已暂停自动补清单。');}
      catch(err){if(model.dialog===d){d.error=err.message;paintLiveWatch();}event('error','工坊修补',err.message);}})();
    return true;
  }
  if(name==='open-trainer'){
    const g=u.detailId?library.get(u.detailId):null;
    open('trainer-live',{query:g?.name||'',appid:g?.id||'',loading:false,error:'',rows:null,detail:null,detailLoading:false,detailError:'',job:null,done:0,total:0,finished:null,installed:null,installedError:'',pendingRemove:''});
    const d=model.dialog;loadTrainerList(d);if(g)runTrainerSearch(d);
    return true;
  }
  if(name==='trainer-detail'){
    const d=model.dialog;if(d?.kind!=='trainer-live'||d.detailLoading||d.job||!b?.dataset?.url)return true;
    loadTrainerDetail(d,b.dataset.url);return true;
  }
  if(name==='trainer-get'){
    const d=model.dialog;if(d?.kind!=='trainer-live'||d.job||model.busy||!b?.dataset?.url)return true;
    const pick=Number(b.dataset.pick)||0;
    startTrainerGet(d,b.dataset.url,pick,d.detail?.downloads?.[pick]?.name);
    return true;
  }
  if(name==='trainer-open'){
    const target=b?.dataset?.name;if(!target)return true;
    (async()=>{try{const r=await liveApi('trainer-open',{name:target});event('ok','修改器',r.msg||'已在资源管理器中打开。');}catch(err){event('error','修改器',err.message);}})();
    return true;
  }
  if(name==='trainer-remove'){
    const d=model.dialog;if(d?.kind!=='trainer-live'||d.job||!b?.dataset?.name)return true;
    const target=b.dataset.name;
    if(d.pendingRemove!==target){d.pendingRemove=target;paintLiveTrainer();return true;}
    d.pendingRemove='';paintLiveTrainer();
    (async()=>{try{const r=await liveApi('trainer-remove',{name:target});for(const line of r.steps||[])event('info','修改器',String(line));event('ok','修改器','已删除 '+target+'。');}
      catch(err){event('error','修改器',err.message);}finally{if(model.dialog===d)await loadTrainerList(d);}})();
    return true;
  }
  if(name==='installed-refresh'){loadInstalled({force:true});return true;}
  if(name==='installed-open'){const id=String(b?.dataset?.appid||'');if(/^[1-9]\d{0,9}$/.test(id))openInstalledDlc(id);return true;}
  if(name==='installed-dlc-reload'){const d=model.dialog;if(d?.kind==='installed-dlc'&&!d.loading&&!Object.keys(d.pending).length)loadInstalledDlc(d);return true;}
  if(name==='installed-restart'){
    const d=model.dialog;if(d?.kind!=='installed-dlc'||d.restarting)return true;
    d.restarting=true;d.note='';d.noteTone='';paintInstalledDlc();
    (async()=>{try{const r=await installedApi('steam-restart',{});for(const line of r.steps||[])event('info',d.name,String(line));d.note='已重启 Steam。';d.noteTone='ok';event('ok',d.name,'已重启 Steam。');}
      catch(err){d.note=installedErrorText(err);d.noteTone='warn';event('error',d.name,'重启 Steam 失败：'+d.note);}
      finally{d.restarting=false;if(model.dialog===d)paintInstalledDlc();}})();
    return true;
  }
  return false;
}
function saveLiveLua(id,text,onSuccess){
  const g=library.get(id);if(!g)return;const expected=g.expectedLua;const rev=generation;
  liveStep('保存 Lua',g.name,async()=>{const r=await liveApi('lua-write',{appid:id,text,expected});await liveLibrary();onSuccess?.();if(generation===rev&&model.dialog?.kind==='lua'&&u.detailId===id)open('detail',{id});event('ok',g.name,r.message||'Lua 已保存。');});
}
// ---- 只读比对、社区候选与净化预检（全部来自本地服务，不使用示例数据）
const liveDate=value=>{const t=Number(value)||0;return t?new Intl.DateTimeFormat('zh-CN',{year:'numeric',month:'2-digit',day:'2-digit',timeZone:'Asia/Shanghai'}).format(new Date(t*1000)):'未知';};
const liveStamp=value=>{const t=Number(value)||0;return t?new Intl.DateTimeFormat('zh-CN',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',timeZone:'Asia/Shanghai'}).format(new Date(t*1000)):'未知';};
const liveModeLabel=mode=>({fixed:'固定版本',auto:'自动选择',mixed:'混合',unavailable:'不可用'})[mode]||'未识别';
const liveHead=id=>{const g=library.get(id);return `<p class="u-client-note">${esc(g?.name||'App ID '+id)} · App ID ${esc(id)} · 只读查询，不会修改本地配置。</p>`;};
const snapshotIcon={current:'check',update:'refresh',missing:'warning',partial:'warning',auth:'warning',network:'error',unavailable:'info'};
function paintLiveSnapshot(){
  const d=model.dialog;if(d?.kind!=='snapshot-live')return;
  $('dialogTitle').textContent='版本比对（只读）';
  const head=liveHead(d.id),r=d.result;
  const actions=()=>`<div class="dialog-actions">${btn('返回游戏详情','back-game')}${r&&['missing','partial','auth','unavailable'].includes(r.state)?btn('查社区候选','community',{icon:'search'}):''}${btn('从 Hub 更新配置','open-hub-live',{icon:'import',primary:true,extra:!canHub()||model.busy?'disabled':''})}</div>`;
  if(d.loading){$('dialogBody').innerHTML=head+`<div class="u-env-note u-busy">${ico('loader')} 正在比对本地配置与 Steam 公开清单…</div>`;return;}
  if(d.error||!r){$('dialogBody').innerHTML=head+`<div class="u-env-note u-note-warn">${ico('warning')} ${esc(d.error||'没有返回比对结果。')}</div>`+actions();return;}
  const hub=r.hub||{},absent=hub.absent||[];
  const hubText=!hub.probed?'未探测（没有可用 Key 或没有 depot）':absent.length&&absent.length===hub.probed?`Hub 缺少全部 ${hub.probed} 个已探测清单`:absent.length?`Hub 缺少 ${absent.length} 个 depot：${absent.join('、')}`:hub.auth?'Hub Key 无效或已过期':hub.network?'Hub 查询失败或被限流':`已探测 ${hub.probed} 个 depot，Hub 均可返回`;
  const rows=[
    ['本地配置',r.local?.lua?`${r.local.depots} 个 depot · ${r.local.cached} 份清单已缓存`:'没有本地 Lua 配置'],
    ['Steam 公开清单',r.remote?.depots?`${esc(r.remote.name||'未命名')} · ${r.remote.depots} 个 depot`:'未取得'],
    ['清单号已变化',r.changed?.length?r.changed.map(x=>`<span class="mono">${esc(x.depot)}</span> ${esc(x.local)} → ${esc(x.remote)}`).join('<br>'):'无'],
    ['本地未登记',r.missing?.length?r.missing.map(x=>`<span class="mono">${esc(x.depot)}</span> ${esc(x.remote)}`).join('<br>'):'无'],
    ['Hub 可用性',esc(hubText)],
    ['比对时间',esc(liveStamp(r.checked_at))]
  ];
  let keyLink='';try{const u=new URL(r.key_url||'');if(u.protocol==='https:')keyLink=`<a href="${esc(u.href)}" target="_blank" rel="noreferrer noopener">打开 Key 申请页面</a>`;}catch{}
  $('dialogBody').innerHTML=head+`<div class="u-env-note${r.state==='current'?'':' u-note-warn'}" role="status">${ico(snapshotIcon[r.state]||'info')} ${esc(r.message)}</div>`+table(['项目','结果'],rows)+(r.need_key&&keyLink?`<p class="u-client-note">${keyLink}</p>`:'')+actions();
}
function paintLiveCommunity(){
  const d=model.dialog;if(d?.kind!=='community-live')return;
  $('dialogTitle').textContent='社区候选';
  const head=liveHead(d.id);
  if(d.loading){$('dialogBody').innerHTML=head+`<div class="u-env-note u-busy">${ico('loader')} 正在查询社区仓库索引…</div>`;return;}
  if(d.error){$('dialogBody').innerHTML=head+`<div class="u-env-note u-note-warn">${ico('warning')} ${esc(d.error)}</div><div class="dialog-actions">${btn('返回游戏详情','back-game')}</div>`;return;}
  if(d.plan){
    const p=d.plan,games=p.games||[];
    const rows=games.map(x=>[`<span class="mono">${esc(x.appid)}</span>`,esc(liveModeLabel(x.mode)),`${x.depots} 个 depot`,x.conflict?'已有本地配置，将替换':'本地没有配置',`${x.changed_refs} 个清单号变化 · ${x.removed_refs} 个登记被移除`,`${x.included} 份包内清单 · ${x.cached} 份本地已有 · ${x.missing} 份缺失`]);
    $('dialogBody').innerHTML=head+`<p class="u-client-note">来源：${esc(p.source||'社区仓库')}${p.using_local_lua?' · 该候选只有清单，沿用本地 Lua':''}。预检已核对 Lua 与清单，应用前会备份。</p>`
      +(rows.length?table(['App ID','版本模式','Depot','本地状态','清单号','清单来源'],rows):'<p class="u-client-note">预检没有返回可应用的游戏。</p>')
      +(p.missing?.length?`<div class="u-env-note u-note-warn">${ico('warning')} 缺少 ${p.missing.length} 份清单，应用后这些 depot 仍需自行补充。</div>`:'')
      +`<div class="dialog-actions">${btn('返回候选','community-back')}${btn('应用候选','community-apply',{primary:true,extra:model.busy||!rows.length?'disabled':''})}</div>`;
    return;
  }
  const rows=d.rows||[];
  const list=rows.map(r=>{
    const found=r.status==='found';
    const detail=found?`${r.lua||0} 个 Lua · ${r.manifests||0} 份清单 · 更新于 ${esc(liveDate(Date.parse(r.updated_at)/1000))}`:esc(r.detail||'查询失败');
    const action=found?(r.can_preview?btn('预检','community-preview',{extra:`data-token="${esc(r.candidate)}"`}):'<small>只有清单，需先导入 Lua</small>'):'';
    return `<div class="u-live-row"><span class="u-entry-name"><b>${esc(r.repo)}</b><small>${detail}</small></span>${action}</div>`;
  }).join('');
  $('dialogBody').innerHTML=head+`<p class="u-client-note">${esc(d.message||'查询只读取仓库索引；选择候选后还会核对 Lua 和清单。')}</p>`
    +(rows.length?`<div class="u-manager-list">${list}</div>`:'<div class="u-manager-empty"><strong>没有可用的社区候选</strong><span>可以改用「替换 Lua」手动导入。</span></div>')
    +`<div class="dialog-actions">${btn('返回游戏详情','back-game')}${btn('重新查询','community',{icon:'refresh',extra:model.busy?'disabled':''})}</div>`;
}
const cleanupAction={restore:'还原原文件',remove:'删除',keep:'保留',skip:'不处理',gone:'已不存在'};
const cleanupKind={kernel:'内核',cfg:'steam.cfg',lua:'Lua'};
function paintLiveCleanup(){
  const d=model.dialog;if(d?.kind!=='cleanup-live')return;
  $('dialogTitle').textContent='净化 Steam';
  const head='<p class="u-client-note">只撤销能核实归属的 Unlock 写入：内核文件、steam.cfg，以及按选择的 Lua。改动前整体备份；无法确认归属的文件不会处理。</p>';
  if(d.loading){$('dialogBody').innerHTML=head+`<div class="u-env-note u-busy">${ico('loader')} 正在核对 Unlock 写入记录…</div>`;return;}
  if(d.done){
    $('dialogBody').innerHTML=head+`<div class="u-env-note" role="status">${ico('check')} 净化完成；Steam 客户端自动更新已恢复，重启 Steam 后生效。</div>`+(d.steps?.length?`<ul class="u-live-steps">${d.steps.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:'')+`<div class="dialog-actions">${btn('关闭','close-dialog',{primary:true})}</div>`;
    return;
  }
  const p=d.plan;
  if(!p){
    $('dialogBody').innerHTML=head+`<div class="u-env-note u-note-warn">${ico('warning')} ${esc(d.error||'没有返回预检结果。')}</div><div class="dialog-actions">${btn('关闭','close-dialog')}${btn('重新预检','load-cleanup-plan')}</div>`;
    return;
  }
  const blocked=p.blocked||[],items=p.items||[],unverified=p.unverified||[];
  const rows=items.map(i=>[esc(i.name),esc(cleanupKind[i.kind]||i.kind||'未知'),esc(cleanupAction[i.action]||i.action),esc(i.reason||'')]);
  const blockedNote=blocked.length?`<div class="u-env-note u-note-warn">${ico('warning')} ${blocked.map(esc).join('；')}</div>`:'';
  const unverifiedNote=unverified.length?`<p class="u-client-note">以下文件没有 Unlock 写入记录，不会按文件名删除：${unverified.map(x=>esc(x.name)).join('、')}</p>`:'';
  const errorNote=d.error?`<div class="u-env-note u-note-warn" role="status">${ico('warning')} ${esc(d.error)}</div>`:'';
  const busy=d.running?`<div class="u-env-note u-busy">${ico('loader')} 正在撤销写入并备份…</div>`:'';
  $('dialogBody').innerHTML=head+blockedNote+`<div class="u-env-note" role="status">${ico(blocked.length||!p.actionable?'info':'check')} ${esc(p.message||'')}</div>`
    +(rows.length?table(['文件','类型','处理','说明'],rows):'')+unverifiedNote+busy+errorNote
    +`<label class="u-keep-lua"><input type="checkbox" id="uLiveKeepLua" ${d.keepLua?'checked':''} ${d.running?'disabled':''}> 保留 Lua 配置</label>`
    +`<p class="u-client-note">取消保留后，确认净化会删除 Unlock 写入的 Lua；游戏库记录和已下载的清单不会被删除。</p>`
    +`<div class="dialog-actions">${btn(d.running?'关闭':'取消','close-dialog')}${btn(d.running?'正在处理…':'确认净化','confirm-live-cleanup',{primary:true,extra:blocked.length||!p.actionable||d.running||model.busy?'disabled':''})}</div>`;
}
async function loadCleanupPlan(keepError){
  const d=model.dialog;if(d?.kind!=='cleanup-live')return;
  const keepFocus=document.activeElement?.id==='uLiveKeepLua';
  if(!keepError)d.error='';
  d.loading=true;paintLiveCleanup();
  try{
    const plan=await liveApi('cleanup-plan?keep_lua='+(d.keepLua?'1':'0'));
    if(model.dialog!==d)return;
    d.loading=false;d.plan=plan;paintLiveCleanup();
  }catch(err){
    if(model.dialog!==d)return;
    d.loading=false;d.plan=null;d.error=err.message;paintLiveCleanup();
  }
  if(keepFocus&&model.dialog===d)$('uLiveKeepLua')?.focus({preventScroll:true});
}
const _uModalContent=uModalContent;
uModalContent=function(d){
  if(d.kind==='installed-dlc'){paintInstalledDlc();return true;}
  if(d.kind==='snapshot-live'){paintLiveSnapshot();return true;}
  if(d.kind==='community-live'){paintLiveCommunity();return true;}
  if(d.kind==='cleanup-live'){paintLiveCleanup();return true;}
  if(d.kind==='watch-live'){paintLiveWatch();return true;}
  if(d.kind==='trainer-live'){paintLiveTrainer();return true;}
  return _uModalContent(d);
};
// ---- 真实 DLC 与创意工坊数据
function dlcMetric(g){return g.dlcLoaded?`${g.dlc.filter(x=>x.included).length} / ${g.dlc.length}`:'尚未读取';}
function dlcNote(g){return g.dlcLoaded?`名称与封面来自 Steam 商店；「已纳入」只表示本地 Lua 登记了该 App ID${g.dlcTruncated?'（列表已截断）':''}。`:'打开「管理 DLC」从 Steam 商店读取名称、封面和本地登记情况。';}
const liveKinds=['dlc','workshop'];
const _showManager=showManager,_paintManager=paintManager,_paintManagerRows=paintManagerRows,_managerSummary=managerSummary;
const liveThumb=cover=>cover?`<span class="u-entry-thumb" aria-hidden="true"><img src="${esc(cover)}" loading="lazy" alt=""></span>`:managerThumb(null);
function liveManagerRows(m){
  const q=(m.search||'').trim().toLocaleLowerCase();
  const rows=(m.rows||[]).filter(x=>x.name.toLocaleLowerCase().includes(q));
  if(m.kind==='workshop')rows.sort((a,b)=>(m.sort==='oldest'?1:-1)*((Number(a.recorded_at)||0)-(Number(b.recorded_at)||0)));
  return rows;
}
function liveManagerSummary(m,len){
  const node=$('uManagerSummary');if(!node)return;
  const total=(m.rows||[]).length;
  node.textContent=m.kind==='dlc'
    ?`显示 ${len} / ${total} 项 · ${(m.rows||[]).filter(x=>x.configured).length} 项已纳入本地配置`
    :`显示 ${len} / ${total} 项 · ${(m.rows||[]).filter(x=>x.installed).length} 项已安装 · 时间为本机记录时间，不是订阅时间`;
}
paintManager=function(){
  const m=manager;if(!m||!liveKinds.includes(m.kind))return _paintManager();
  const label=m.kind==='dlc'?'搜索 DLC 名称':'搜索 Mod 名称';
  $('uManagerBody').innerHTML=`<div class="u-manager-tools"><label class="search-field">${ico('search')}<input type="search" id="uManagerSearch" aria-label="${label}" placeholder="${label}" autocomplete="off" value="${esc(m.search||'')}"></label>${m.kind==='workshop'?'<select id="uWorkshopSort" aria-label="记录时间排序"><option value="newest">最近记录优先</option><option value="oldest">最早记录优先</option></select>':''}</div><div class="u-manager-list" id="uManagerList" aria-label="项目列表"></div><div class="u-manager-footer"><p id="uManagerSummary" aria-live="polite"></p></div><p class="u-client-note" id="uManagerNote">${esc(m.message||'')}</p>`;
  paintManagerRows();
};
paintManagerRows=function({keepScroll=false}={}){
  const m=manager;if(!m||!liveKinds.includes(m.kind))return _paintManagerRows({keepScroll});
  const root=$('uManagerList');if(!root)return;
  const top=root.scrollTop;
  if(m.loading){root.innerHTML=`<div class="u-manager-empty u-busy">${ico('loader')}<strong>正在读取${m.kind==='dlc'?' Steam 商店 DLC':'本机创意工坊记录'}…</strong></div>`;liveManagerSummary(m,0);return;}
  if(m.error){root.innerHTML=`<div class="u-manager-empty attention"><strong>读取失败</strong><span>${esc(m.error)}</span></div>`;liveManagerSummary(m,0);return;}
  const rows=liveManagerRows(m);
  root.innerHTML=rows.length?rows.map(x=>m.kind==='dlc'
    ?`<div class="u-manager-row">${liveThumb(x.cover)}<span class="u-entry-name"><b>${esc(x.name)}</b><small>App ID ${esc(x.appid)} · ${x.configured?'已纳入本地配置':'未纳入本地配置'}</small></span></div>`
    :`<div class="u-manager-row" data-workshop-id="${esc(x.id)}">${liveThumb(x.cover)}<span class="u-entry-name"><b>${esc(x.name)}</b><small>${x.creator?esc(x.creator)+' · ':''}本地记录时间 ${esc(liveDate(x.recorded_at))} · ${x.installed?'已安装':'未安装'}</small></span>${x.installed?`<button class="btn" type="button" data-live="open-folder" data-id="${esc(x.id)}">${ico('folder')}打开文件夹</button>`:''}</div>`).join('')
    :`<div class="u-manager-empty"><strong>${m.search?'没有匹配的项目':m.kind==='dlc'?'Steam 商店没有登记这个游戏的 DLC':'本机没有这个游戏的创意工坊记录'}</strong>${m.search?'<span>更换搜索词或清空筛选。</span>':''}</div>`;
  if(keepScroll)root.scrollTop=top;
  liveManagerSummary(m,rows.length);
};
managerSummary=function(g,len){const m=manager;if(m&&liveKinds.includes(m.kind))return liveManagerSummary(m,len??liveManagerRows(m).length);return _managerSummary(g,len);};
async function loadLiveManager(kind,id){
  const m=manager;if(!m)return;
  try{
    const r=await liveApi((kind==='dlc'?'dlc?appid=':'workshop?appid=')+encodeURIComponent(id));
    if(manager!==m||m.id!==id)return;
    m.loading=false;m.rows=Array.isArray(r.items)?r.items:[];m.message=r.message||'';
    if(kind==='dlc'){const g=library.get(id);if(g){g.dlc=m.rows.map(x=>({name:x.name,included:!!x.configured}));g.dlcLoaded=true;g.dlcTruncated=!!r.truncated;}}
    if(manager===m&&$('uManager').open){const note=$('uManagerNote');if(note)note.textContent=m.message;paintManagerRows({keepScroll:true});}
    if(model.dialog?.kind==='detail')unifiedInspectorDraw();
  }catch(err){
    if(manager!==m)return;
    m.loading=false;m.error=err.message;paintManagerRows();
  }
}
showManager=function(kind,trigger){
  if(!liveKinds.includes(kind))return _showManager(kind,trigger);
  _showManager(kind,trigger);
  if(!manager||manager.kind!==kind)return;
  manager.loading=true;manager.rows=null;manager.error='';manager.message='';paintManagerRows();
  loadLiveManager(kind,manager.id);
};
function bindLiveForms(){
  $('dialogBody').addEventListener('submit',e=>{
    if(e.target.id==='uTrainerForm'){e.preventDefault();const d=model.dialog;if(d?.kind!=='trainer-live'||d.loading||d.job)return;d.query=$('uTrainerQuery')?.value??d.query;runTrainerSearch(d);return;}
    if(!['uLiveKeyForm','uLivePathForm'].includes(e.target.id))return;e.preventDefault();const key=e.target.id==='uLiveKeyForm',dialog=model.dialog,value=$(key?'uRealKey':'uRealPath').value;
    liveStep(key?'验证 Key':'保存目录','Steam 环境',async()=>{await liveApi(key?'key':'steam-dir',key?{apikey:value}:{steam_dir:value});await Promise.all([liveHealth(),key?Promise.resolve():liveLibrary()]);if(model.dialog===dialog)$('dialog').close();event('ok','Steam 环境',key?'Key 已验证并保存。':'Steam 目录已保存。');});
  });
  $('dialogBody').addEventListener('change',e=>{if(e.target.id!=='uLiveKeepLua'||model.dialog?.kind!=='cleanup-live'||model.dialog.running)return;model.dialog.keepLua=e.target.checked;loadCleanupPlan();});
  $('dialogBody').addEventListener('change',e=>{const id=e.target?.dataset?.installedDlc;if(!id)return;const d=model.dialog;if(d?.kind==='installed-dlc')toggleInstalledDlc(d,id,e.target.checked===true);});
  $('uManagerBody').addEventListener('click',async e=>{
    const target=e.target.closest('[data-live]');if(!target||!manager||target.dataset.live!=='open-folder')return;
    try{const r=await liveApi('workshop-open',{appid:manager.id,id:target.dataset.id});event('ok','创意工坊','已在资源管理器中打开：'+r.msg);}
    catch(err){event('error','创意工坊',err.message);}
  });
}
// ---- 工坊 / 更新自动修补：状态与事件都来自本地服务的监听线程
const watchLabel=s=>!s||!s.running?'未启动':s.enabled?'监听中':'已暂停';
let watchStateAt=0;
async function refreshWatchState(force){
  const node=$('uWatchState');if(!node)return;
  const stamp=performance.now();if(!force&&stamp-watchStateAt<1500)return;watchStateAt=stamp;
  try{const s=await liveApi('workshop-watch');node.textContent=`${watchLabel(s)} · 已补好 ${s.fixed||0} · 补不到 ${s.failed||0}${s.msg?' · '+s.msg:''}`;}
  catch{node.textContent='无法读取修补状态。';}
}
async function loadLiveWatch(d){
  if(d?.kind!=='watch-live')return;
  try{const s=await liveApi('workshop-watch');if(model.dialog!==d)return;d.status=s;d.error='';}
  catch(err){if(model.dialog!==d)return;d.status=null;d.error=err.message;}
  finally{d.loading=false;}
  if(model.dialog===d)paintLiveWatch();
}
function paintLiveWatch(){
  const d=model.dialog;if(d?.kind!=='watch-live')return;
  $('dialogTitle').textContent='工坊 / 更新自动修补';
  const head='<p class="u-client-note">Steam 下载创意工坊内容或游戏更新失败（Failed to get manifest request code）时，自动把缺失的清单补进 depotcache。需要有效的 Hub Key；只读取 Steam 日志并下载清单，不会改动游戏文件。</p>';
  const actions=()=>`<div class="dialog-actions">${btn('关闭','close-dialog')}${btn('重新读取','refresh-watch',{icon:'refresh',extra:d.loading?'disabled':''})}${btn(d.status?.enabled?'暂停自动修补':'开启自动修补','toggle-watch',{primary:true,extra:d.loading||!d.status?.running?'disabled':''})}</div>`;
  if(d.loading){$('dialogBody').innerHTML=head+`<div class="u-env-note u-busy">${ico('loader')} 正在读取修补状态…</div>`+actions();return;}
  const s=d.status;
  if(d.error||!s){$('dialogBody').innerHTML=head+`<div class="u-env-note u-note-warn">${ico('warning')} ${esc(d.error||'没有返回修补状态。')}</div>`+actions();return;}
  const events=(s.events||[]).slice(-40).reverse();
  const list=events.map(e=>{
    const extra=[e.app?'app '+e.app:'',e.depot?'depot '+e.depot:'',e.attempt?'第 '+e.attempt+' 次':'',e.why||''].filter(Boolean).join(' · ');
    return `<div class="u-live-row"><span class="u-entry-name"><b>${esc(e.msg||'')}</b><small>${esc(extra||'—')}</small></span><span class="mono">${esc(e.t||'')}</span></div>`;
  }).join('');
  $('dialogBody').innerHTML=head+(s.msg?`<div class="u-env-note u-note-warn">${ico('info')} ${esc(s.msg)}</div>`:'')
    +table(['项目','数值'],[['当前状态',esc(watchLabel(s))],['已补好',String(s.fixed||0)],['补不到',String(s.failed||0)],['扫描次数',String(s.scans||0)],['运行时长',Number(s.since_h||0).toFixed(2)+' 小时']])
    +(events.length?`<div class="u-manager-list">${list}</div>`:'<div class="u-manager-empty"><strong>暂无事件</strong><span>Steam 日志里出现清单缺失时会自动尝试修补。</span></div>')+actions();
}
// ---- 修改器：搜索 → 下载项 → 下载 → 本地库；数据来自 flingtrainer.com 公开页面，文件落到 trainers/
const trainerKind={zip:'压缩包 · 下载后自动解压',exe:'可执行文件',archive:'压缩包 · 需自行解压'};
const liveSize=bytes=>{const n=Number(bytes)||0;return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB';};
const trainerPercent=d=>{const total=Number(d.total)||0,done=Number(d.done)||0;return total?Math.min(100,Math.round(done*100/total)):0;};
function updateTrainerProgress(d){
  const pct=trainerPercent(d),label=$('uTrainerProgress'),bar=$('uTrainerBar');
  if(label)label.textContent=pct+'%';
  if(bar)bar.style.width=pct+'%';
}
async function loadTrainerList(d){
  try{const rows=await liveApi('trainer-list');if(model.dialog!==d)return;d.installed=Array.isArray(rows)?rows:[];d.installedError='';}
  catch(err){if(model.dialog!==d)return;d.installed=null;d.installedError=err.message;}
  if(model.dialog===d)paintLiveTrainer();
}
function paintLiveTrainer(){
  const d=model.dialog;if(d?.kind!=='trainer-live')return;
  const active=document.activeElement,keep=active&&$('dialogBody').contains(active)?active.id:null;
  const typed=$('uTrainerQuery');if(typed)d.query=typed.value;
  $('dialogTitle').textContent='修改器';
  const busy=Boolean(d.job)||d.loading||d.detailLoading;
  let html='<p class="u-client-note">索引来自 gamezonelabs 公开目录与本地 GCM 库，支持中英文；风灵系直接下载到 trainers/，TheCheatScript 的文件在 MEGA，会打开浏览器。修改器是第三方可执行文件，运行前请自行确认来源。</p>'
    +`<form id="uTrainerForm" class="u-search-form"><label class="search-field">${ico('search')}<input id="uTrainerQuery" type="search" autocomplete="off" maxlength="180" placeholder="游戏名称（中英文都行）" aria-label="搜索修改器" value="${esc(d.query||'')}" ${d.job?'disabled':''}></label><button type="submit" class="btn primary" ${busy?'disabled':''}>${ico('search')}搜索</button></form>`;
  if(d.loading)html+=`<div class="u-env-note u-busy">${ico('loader')} 正在搜索修改器…</div>`;
  else if(d.error)html+=`<div class="u-env-note u-note-warn">${ico('warning')} ${esc(d.error)}</div>`;
  else if(d.job)html+=`<div class="u-env-note u-busy">${ico('loader')} 正在下载：${esc(d.job)} <span class="mono" id="uTrainerProgress">${trainerPercent(d)}%</span></div><div class="u-live-progress"><i id="uTrainerBar" style="width:${trainerPercent(d)}%"></i></div>`;
  else if(d.finished)html+=`<div class="u-env-note" role="status">${ico('check')} ${esc(d.finished)}</div>`;
  if(Array.isArray(d.rows)&&!d.job){
    html+=d.tried?.length>1?`<p class="u-client-note">「${esc(d.tried[0])}」没有结果，已改用「${esc(d.tried[d.tried.length-1])}」。</p>`:'';
    html+=d.rows.length?`<div class="u-manager-list">${d.rows.map(r=>`<div class="u-live-row"><span class="u-entry-name"><b>${esc(r.title)}</b><small>${esc(String(r.url||'').replace(/^https?:\/\//,''))}</small></span>${btn('查看下载项','trainer-detail',{extra:`data-url="${esc(r.url)}"${busy?' disabled':''}`})}</div>`).join('')}</div>`
      :'<div class="u-manager-empty"><strong>没有找到匹配的修改器</strong><span>换个名称或英文名再试。</span></div>';
  }
  if(d.detailLoading)html+=`<div class="u-env-note u-busy">${ico('loader')} 正在读取下载项…</div>`;
  else if(d.detailError)html+=`<div class="u-env-note u-note-warn">${ico('warning')} ${esc(d.detailError)}</div>`;
  else if(d.detail){
    const files=d.detail.downloads||[];
    html+=`<p class="u-client-note">${esc(d.detail.title||'下载项')}${d.detail.version?' · 版本 '+esc(d.detail.version):''}</p>`
      +(files.length?`<div class="u-manager-list">${files.map((x,i)=>`<div class="u-live-row"><span class="u-entry-name"><b>${esc(x.name)}</b><small>${esc(trainerKind[x.kind]||x.kind||'文件')}</small></span>${btn('下载','trainer-get',{icon:'import',extra:`data-url="${esc(d.detail.url)}" data-pick="${i}"${busy?' disabled':''}`})}</div>`).join('')}</div>`
        :'<div class="u-manager-empty"><strong>这个页面没有可下载的文件</strong></div>');
  }
  html+='<p class="u-client-note">已下载到 trainers/</p>';
  if(d.installedError)html+=`<div class="u-env-note u-note-warn">${ico('warning')} ${esc(d.installedError)}</div>`;
  else if(d.installed===null)html+=`<div class="u-env-note u-busy">${ico('loader')} 正在读取已下载列表…</div>`;
  else html+=d.installed.length?`<div class="u-manager-list">${d.installed.map(r=>`<div class="u-live-row"><span class="u-entry-name"><b>${esc(r.name)}</b><small>${esc(liveSize(r.size))} · ${Number(r.files)||0} 个文件 · ${esc(liveDate(r.mtime))}</small></span><span class="u-live-actions">${btn('打开','trainer-open',{icon:'folder',extra:`data-name="${esc(r.name)}"`})}${btn(d.pendingRemove===r.name?'确认删除':'删除','trainer-remove',{extra:`data-name="${esc(r.name)}"${d.job?' disabled':''}`})}</span></div>`).join('')}</div>`
    :'<div class="u-manager-empty"><strong>还没有下载过修改器</strong></div>';
  html+=`<div class="dialog-actions">${u.detailId?btn('返回游戏详情','back-game'):''}${btn('关闭','close-dialog')}</div>`;
  $('dialogBody').innerHTML=html;
  if(keep)$(keep)?.focus({preventScroll:true});
}
async function runTrainerSearch(d){
  const q=(d.query||'').trim();
  if(!q){notice('先输入游戏名称，中英文都可以。');const box=$('uTrainerQuery');if(box)box.focus();return;}
  if(d.loading||d.job)return;
  d.loading=true;d.error='';d.rows=null;d.tried=null;d.detail=null;d.detailError='';d.finished=null;paintLiveTrainer();
  try{
    const r=await liveApi('trainer-search?q='+encodeURIComponent(q)+(d.appid?'&appid='+encodeURIComponent(d.appid):''));
    if(model.dialog!==d)return;
    d.rows=Array.isArray(r.results)?r.results:[];d.tried=Array.isArray(r.tried)?r.tried:null;
    event('info','修改器','搜索「'+q+'」命中 '+d.rows.length+' 个结果。');
  }catch(err){if(model.dialog!==d)return;d.error=err.message;event('error','修改器',err.message);}
  finally{d.loading=false;}
  if(model.dialog===d)paintLiveTrainer();
}
async function loadTrainerDetail(d,url){
  d.detailLoading=true;d.detailError='';d.detail=null;d.finished=null;paintLiveTrainer();
  try{
    const r=await liveApi('trainer-detail?url='+encodeURIComponent(url));
    if(model.dialog!==d)return;
    d.detail={url,title:r.title||'',version:r.version||'',downloads:Array.isArray(r.downloads)?r.downloads:[]};
  }catch(err){if(model.dialog!==d)return;d.detailError=err.message;event('error','修改器',err.message);}
  finally{d.detailLoading=false;}
  if(model.dialog===d)paintLiveTrainer();
}
async function liveTrainerJob(d,jid){
  if(!/^[a-f0-9]{12}$/i.test(String(jid)))throw Error('后台未返回有效任务编号。');
  let failures=0;const until=Date.now()+30*60*1000;
  while(Date.now()<until){
    await new Promise(resolve=>setTimeout(resolve,700));let row;
    try{row=await liveApi('job?id='+encodeURIComponent(jid));failures=0;}
    catch(error){if(++failures>=3)throw Error('无法读取后台任务。任务可能仍在运行，请先检查再重试。');continue;}
    d.done=Number(row.progress?.done)||0;d.total=Number(row.total)||0;
    if(model.dialog===d)updateTrainerProgress(d);
    if(row.state==='running')continue;
    if(row.state!=='done')throw Error(row.error||'下载任务未完成。');
    return row;
  }
  throw Error('等待超时，后台任务可能仍在运行。');
}
function startTrainerGet(d,url,pick,name){
  const label=name||'修改器文件';
  liveStep('下载修改器','修改器',async()=>{
    d.job=label;d.done=0;d.total=0;d.finished=null;d.error='';paintLiveTrainer();
    try{
      const ticket=await liveApi('trainer-get',{url,pick});
      const row=await liveTrainerJob(d,ticket.job);
      for(const line of Array.isArray(row.log)?row.log:[])event('info','修改器',String(line));
      d.finished='下载完成：'+label+'。';
      event('ok','修改器','下载完成：'+label+'。');
    }catch(err){d.error=err.message;event('error','修改器',err.message);}
    finally{d.job=null;if(model.dialog===d)paintLiveTrainer();}
    await loadTrainerList(d);
  });
}
// ---- 已安装游戏 · 管理 DLC：单独入口，绕开入库；只写 addappid，不调用 /api/unlock，不下载任何内容
const installed={loading:false,loaded:false,rows:null,error:'',detail:'',needsSetup:false,steamDir:'',message:''};
const installedLimits='<p class="u-client-note">只对本体已拥有的游戏有意义：DLC 内容在本体 depot 里，所以不需要下载。若某个 DLC 有独立 depot（例如 Soundtrack 1536810 的 1536811），授权能开，但内容可能不完整——这里只登记授权，不代表已下载。没有 lua 的游戏第一次勾选会新建文件，文件名固定 <span class="mono">&lt;appid&gt;.lua</span>，路径 <span class="mono">Steam/config/lua</span>。</p>';
async function installedApi(path,body){
  const response=await fetch('/api/'+path,body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  let data=null;try{data=await response.json();}catch{}
  if(!response.ok||data?.ok===false){
    const steps=Array.isArray(data?.steps)&&data.steps.length?data.steps.join('；'):'';
    const error=new Error(String(data?.error||steps||`请求失败（${response.status}）`));error.status=response.status;throw error;
  }
  return data;
}
const installedNeedsSetup=err=>Number(err?.status)===502&&String(err?.message||'').includes('steamapps');
function installedErrorText(err){
  const status=Number(err?.status)||0,text=String(err?.message||'').trim();
  if(status===409)return '入库任务正在运行，完成后再改';
  if(installedNeedsSetup(err))return '读不到 Steam 目录';
  return text||'请求失败';
}
const installedSize=bytes=>{const n=Number(bytes)||0;if(n<=0)return '体积未知';const gb=n/1073741824;return (gb>=1?gb.toFixed(1):gb.toFixed(2))+' GB';};
const installedRow=x=>`<button type="button" class="u-installed-row" data-action="installed-open" data-appid="${esc(x.appid)}" aria-label="管理 ${esc(x.name)} 的 DLC">${liveThumb(x.cover)}<span class="u-entry-name"><b>${esc(x.name)}</b><small class="mono">App ID ${esc(x.appid)}</small></span><span class="u-installed-meta"><span class="u-installed-size">${esc(installedSize(x.size))}</span><span class="u-badge${x.hasLua?' on':''}">${x.hasLua?'已写 lua':'未写 lua'}</span></span></button>`;
function paintInstalled(){
  const node=$('uInstalledBody'),refresh=$('uInstalledRefresh');
  if(!node)return;
  if(refresh){refresh.disabled=installed.loading;refresh.setAttribute('aria-busy',String(installed.loading));}
  if(installed.loading){node.innerHTML=`<div class="u-env-note u-busy">${ico('loader')} 正在读取 Steam 已安装列表…</div>`;return;}
  if(installed.error){
    const detail=installed.detail&&installed.detail!==installed.error?`<span class="u-installed-detail">${esc(installed.detail)}</span>`:'';
    node.innerHTML=`<div class="u-env-note u-note-warn" role="status">${ico('warning')} <span><strong>${esc(installed.error)}</strong>${detail}</span>${installed.needsSetup?btn('打开设置','setup',{icon:'settings'}):''}</div><div class="dialog-actions">${btn('重试','installed-refresh',{icon:'refresh'})}</div>`;
    return;
  }
  const rows=installed.rows||[];
  if(!rows.length){
    node.innerHTML=`<div class="u-manager-empty"><strong>Steam 里没有已安装的游戏</strong><span>多半是 Steam 路径没配对。</span><div>${btn('打开设置','setup',{icon:'settings'})}</div></div>`;
    return;
  }
  node.innerHTML=`<div class="u-installed-list">${rows.map(installedRow).join('')}</div>`
    +`<p class="u-client-note">共 ${rows.length} 款 · ${rows.filter(x=>x.hasLua).length} 款已写 lua · 点整行打开 DLC 面板。${esc(installed.message)}</p>`
    +installedLimits;
}
async function loadInstalled({force=false,quiet=false}={}){
  if(installed.loading||(installed.loaded&&!force))return;
  if(!quiet){installed.loading=true;paintInstalled();}
  try{
    const r=await installedApi('installed');
    installed.rows=(Array.isArray(r.items)?r.items:[]).map(x=>{
      const appid=String(x.appid??'');
      return {appid,name:String(x.name??'').trim()||('App ID '+appid),size:Number(x.size)||0,updated:Number(x.updated)||0,hasLua:x.has_lua===true,cover:localCover(typeof x.cover==='string'?x.cover:'',appid)};
    }).filter(x=>/^[1-9]\d{0,9}$/.test(x.appid));
    installed.steamDir=String(r.steam_dir||'');installed.message=String(r.message||'');
    installed.error='';installed.detail='';installed.needsSetup=false;installed.loaded=true;
  }catch(err){
    installed.rows=null;installed.loaded=false;installed.error=installedErrorText(err);installed.detail=String(err?.message||'');installed.needsSetup=installedNeedsSetup(err);
  }
  installed.loading=false;paintInstalled();
}
function openInstalledDlc(appid){
  const row=(installed.rows||[]).find(x=>x.appid===appid);
  open('installed-dlc',{appid,name:row?.name||('App ID '+appid),loading:true,items:null,total:0,truncated:false,message:'',error:'',detail:'',status:0,pending:{},note:'',noteTone:'',restarting:false});
  loadInstalledDlc(model.dialog);
}
async function fetchInstalledDlc(d){
  const r=await installedApi('dlc?appid='+encodeURIComponent(d.appid));
  if(model.dialog!==d)return;
  d.items=(Array.isArray(r.items)?r.items:[]).map(x=>{
    const appid=String(x.appid??'');
    return {appid,name:String(x.name??'').trim()||('App ID '+appid),cover:localCover(typeof x.cover==='string'?x.cover:'',appid),configured:x.configured===true};
  });
  d.total=Number(r.total)||d.items.length;d.truncated=r.truncated===true;d.message=String(r.message||'');
  d.error='';d.detail='';d.status=0;
}
async function loadInstalledDlc(d){
  if(d?.kind!=='installed-dlc')return;
  d.loading=true;d.error='';d.detail='';d.status=0;paintInstalledDlc();
  try{await fetchInstalledDlc(d);}
  catch(err){if(model.dialog!==d)return;d.items=null;d.error=installedErrorText(err);d.detail=String(err?.message||'');d.status=Number(err?.status)||0;}
  d.loading=false;
  if(model.dialog===d)paintInstalledDlc();
}
const installedDlcRow=x=>{
  const d=model.dialog,pending=d.pending[x.appid],checked=pending?pending.want:x.configured;
  return `<div class="u-manager-row">${liveThumb(x.cover)}<span class="u-entry-name"><b>${esc(x.name)}</b><small>App ID ${esc(x.appid)} · ${pending?'正在提交…':x.configured?'已授权':'未授权'}</small></span><span class="u-live-actions">${pending?`<span class="u-busy" aria-hidden="true">${ico('loader')}</span>`:''}<label class="u-dlc-check"><input type="checkbox" data-installed-dlc="${esc(x.appid)}" ${checked?'checked':''} ${pending?'disabled':''} aria-label="授权 ${esc(x.name)}"> 授权</label></span></div>`;
};
function paintInstalledDlc(){
  const d=model.dialog;if(d?.kind!=='installed-dlc')return;
  const body=$('dialogBody'),active=document.activeElement;
  const focusId=active&&body.contains(active)?active.dataset?.installedDlc||null:null,scroll=body.scrollTop;
  $('dialogTitle').textContent='管理 DLC · '+d.name;
  const head=`<p class="u-client-note">${esc(d.name)} · App ID ${esc(d.appid)} · 只把 <span class="mono">addappid</span> 写进 <span class="mono">Steam/config/lua/${esc(d.appid)}.lua</span>，不下载任何内容，也不走入库。</p>`;
  const footer=`<div class="dialog-actions u-installed-restart"><span class="u-client-note">重启 Steam 后生效（会结束并重新启动 Steam 进程）</span>${btn(d.restarting?'正在重启…':'重启 Steam','installed-restart',{icon:'refresh',extra:d.restarting?'disabled':''})}</div>`;
  const note=d.note?`<div class="u-env-note${d.noteTone==='warn'?' u-note-warn':''}" role="status">${ico(d.noteTone==='warn'?'warning':d.noteTone==='ok'?'check':'info')} ${esc(d.note)}</div>`:'';
  if(d.loading){body.innerHTML=head+`<div class="u-env-note u-busy">${ico('loader')} 正在读取 Steam 商店登记的 DLC…</div>`+footer+`<div class="dialog-actions">${btn('关闭','close-dialog')}</div>`;return;}
  if(d.error){
    const detail=d.detail&&d.detail!==d.error?`<span class="u-installed-detail">${esc(d.detail)}</span>`:'';
    body.innerHTML=head+`<div class="u-env-note u-note-warn" role="status">${ico('warning')} <span><strong>${esc(d.error)}</strong>${detail}</span></div>`+footer+`<div class="dialog-actions">${btn('重新读取','installed-dlc-reload',{icon:'refresh'})}${btn('关闭','close-dialog')}</div>`;
    return;
  }
  const items=d.items||[],done=items.filter(x=>x.configured).length;
  const summary=`<div class="u-env-note" role="status">${ico('check')}<span><span class="mono">${done} / ${items.length}</span> 已授权${d.truncated?`（Steam 商店共登记 ${d.total} 项，这里只列出前 ${items.length} 项）`:''}</span></div>`;
  const list=items.length?`<div class="u-manager-list">${items.map(installedDlcRow).join('')}</div>`:`<div class="u-manager-empty"><strong>Steam 商店没有登记这个游戏的 DLC</strong><span>${esc(d.message||'没有可授权的条目。')}</span></div>`;
  body.innerHTML=head+summary+list+note+installedLimits+footer+`<div class="dialog-actions">${btn('重新读取','installed-dlc-reload',{icon:'refresh'})}${btn('关闭','close-dialog')}</div>`;
  body.scrollTop=scroll;
  if(focusId)body.querySelector(`[data-installed-dlc="${CSS.escape(focusId)}"]`)?.focus({preventScroll:true});
}
async function toggleInstalledDlc(d,id,want){
  if(d?.kind!=='installed-dlc'||!id||d.pending[id])return;
  d.pending[id]={want};d.note='';d.noteTone='';paintInstalledDlc();
  let note='',tone='ok';
  try{
    const r=await installedApi('dlc-apply',{appid:d.appid,dlc:[id],mode:want?'add':'remove'});
    note=r.changed===false?'未变化':String(r.message||(want?'已写入授权。':'已取消授权。'));
    if(r.changed===false)tone='neutral';
    event(r.changed===false?'info':'ok',d.name,'DLC '+id+'：'+note);
    try{await fetchInstalledDlc(d);}catch(err){note='写入已完成，但重新读取 DLC 列表失败：'+installedErrorText(err);tone='warn';}
  }catch(err){
    note=installedErrorText(err);tone='warn';
    event('error',d.name,'DLC '+id+'：'+note);
  }
  delete d.pending[id];
  if(model.dialog===d){d.note=note;d.noteTone=tone;paintInstalledDlc();}
  if(tone==='ok')loadInstalled({force:true,quiet:true});
}
const _uGo=uGo;
uGo=function(page,options){_uGo(page,options);if(page==='tools')loadInstalled();};
