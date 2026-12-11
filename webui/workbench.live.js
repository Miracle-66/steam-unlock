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
  renderSetup();paintEnvironment();paintClientSettings();renderInspector();if(model.dialog?.kind==='add-games')paintSearchModal();}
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
  $('dialogTitle').textContent='ManifestHub Key';$('dialogBody').innerHTML=`<p class="u-client-note">当前状态：${keyText()}。Key 仅保存到本地服务。</p><form id="uLiveKeyForm"><label for="uRealKey">API Key</label><input type="password" id="uRealKey" class="input-text" required maxlength="76" pattern="[0-9a-fA-F]{76}" autocomplete="off" ${model.busy?'disabled':''}><div class="dialog-actions"><button class="btn primary" type="submit" ${model.busy?'disabled':''}>验证并保存</button></div></form>`;}
function liveFolderForm(){
  $('dialogTitle').textContent='设置 Steam 目录';$('dialogBody').innerHTML=`<form id="uLivePathForm"><label for="uRealPath">包含 steam.exe 的安装文件夹</label><input class="input-text" type="text" id="uRealPath" required value="${esc(live.health?.steam_dir||'')}"><div class="dialog-actions"><button class="btn primary" type="submit">保存目录</button></div></form>`;}
function liveAction(name,b){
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
    open('hub-live',{id:g.id});return true;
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
  if(name==='client-cleanup'){notice('净化尚未接入真实客户端。');return true;}
  if(name==='confirm-client-change'){
    const d=model.dialog;if(d?.kind!=='client-downgrade'||d.running||d.done||model.busy)return true;
    d.error='';d.running=true;paintClientDialog();liveStep('回退 Steam 客户端','Steam 客户端',async()=>{try{const job=await liveJob('client-downgrade',{});await liveHealth();d.done=job.state==='done';event(d.done?'ok':'warn','Steam 客户端',d.done?'已回退并禁止自动更新。':job.error||'回退后未能禁止自动更新。');if(!d.done)d.error=job.error||'客户端已覆盖，但没有成功冻结。';}catch(error){d.error=error.message;try{await liveHealth();}catch{}throw error;}finally{d.running=false;}});return true;
  }
  return false;
}
function saveLiveLua(id,text,onSuccess){
  const g=library.get(id);if(!g)return;const expected=g.expectedLua;const rev=generation;
  liveStep('保存 Lua',g.name,async()=>{const r=await liveApi('lua-write',{appid:id,text,expected});await liveLibrary();onSuccess?.();if(generation===rev&&model.dialog?.kind==='lua'&&u.detailId===id)open('detail',{id});event('ok',g.name,r.message||'Lua 已保存。');});
}
function bindLiveForms(){
  $('dialogBody').addEventListener('submit',e=>{if(!['uLiveKeyForm','uLivePathForm'].includes(e.target.id))return;e.preventDefault();const key=e.target.id==='uLiveKeyForm',dialog=model.dialog,value=$(key?'uRealKey':'uRealPath').value;
    liveStep(key?'验证 Key':'保存目录','Steam 环境',async()=>{await liveApi(key?'key':'steam-dir',key?{apikey:value}:{steam_dir:value});await Promise.all([liveHealth(),key?Promise.resolve():liveLibrary()]);if(model.dialog===dialog)$('dialog').close();event('ok','Steam 环境',key?'Key 已验证并保存。':'Steam 目录已保存。');});
  });
}
