'use strict';
const levelLabels = {info:'信息',ok:'信息',warn:'警告',error:'错误',active:'运行'};
const themeMedia = window.matchMedia?.('(prefers-color-scheme: dark)');
function setTheme(){document.documentElement.dataset.theme=preferences.theme==='system'?(themeMedia?.matches?'dark':'light'):preferences.theme;}
function persistPreferences(){try{localStorage.setItem('steam-unlock.preview.preferences.v1',JSON.stringify(preferences));return true;}catch{return false;}}
function sourceLinks(g){return `<div class="source-links"><span>外部查找 Lua · App ID ${g.id}</span>${preferences.sources.map(x=>{
  const href=sourceUrl(x.url,g.id);return href?`<a href="${esc(href)}" target="_blank" rel="noopener noreferrer" data-source="${esc(x.name)}" data-appid="${g.id}" title="在浏览器打开此来源">${esc(x.name)} ${ico('external')}</a>`:'';
}).join('')}</div>`;}
function sourceBox(g){return `<div class="source-box">${sourceLinks(g)}<p>网站在新窗口打开。下载后可回到「替换 Lua」预览文件；来源可能没有该 App ID。</p></div>`;}
function aboutContent(){return `<div class="about-head"><span class="mark">${ico('gamepad')}</span><div><h3>Steam Unlock</h3><p>本地游戏工作区</p></div></div><dl class="about-meta"><div><dt>版本</dt><dd>0.4.0 · 桌面交互预览</dd></div><div><dt>运行模式</dt><dd>离线模拟；手动点击来源会打开外部网站。</dd></div><div><dt>数据</dt><dd>不操作 Steam，不保存真实 Key；主题和来源保存在当前浏览器。</dd></div></dl><div class="shortcut-list"><span><kbd>Ctrl K</kbd> 搜索添加</span><span><kbd>Ctrl F</kbd> 查找已添加</span><span><kbd>Ctrl J</kbd> 输出日志</span></div><div class="dialog-actions"><a class="text-link" href="original.html">对照原版 ${ico('compare')}</a><a class="text-link" href="desktop-classic.html">上一版外观</a>${btn('关闭','close-dialog',{primary:true})}</div>`;}
function settingsContent(){const opt=(key,label)=>`<option value="${key}" ${preferences.theme===key?'selected':''}>${label}</option>`;return `<form class="settings-form" id="settingsForm"><div class="setting-row"><label class="settings-label" for="themeSetting">界面主题</label><select id="themeSetting">${opt('system','跟随系统')}${opt('light','浅色')}${opt('dark','深色')}</select></div><div class="source-box"><strong>Lua 外部来源</strong><p>两条 HTTPS 链接均需包含 <code>{appid}</code>，打开时替换为所选游戏的 App ID。</p><div class="source-fields">${preferences.sources.map((item,i)=>`<label>来源 ${i+1} 名称<input class="input-text" id="sourceName${i}" maxlength="32" value="${esc(item.name)}" required></label><label>来源 ${i+1} 链接<input class="input-text" id="sourceUrl${i}" type="url" maxlength="400" value="${esc(item.url)}" required></label>`).join('')}</div></div><p id="settingsError" class="inline-error" role="status"></p><div class="dialog-actions">${btn('恢复默认来源','source-defaults')}<button class="btn primary" type="submit">保存设置</button></div></form>`;}
function saveSettings(e){if(e.target.id!=='settingsForm')return;e.preventDefault();const sources=[0,1].map(i=>({name:$('sourceName'+i).value.trim(),url:$('sourceUrl'+i).value.trim()}));if(!validSources(sources)){$('settingsError').textContent='请输入来源名称和含有 {appid} 的 HTTPS 链接；不接受带用户名或密码的地址。';return;}preferences.theme=$('themeSetting').value;preferences.sources=sources;setTheme();const saved=persistPreferences();renderInspector();$('dialog').close();event('ok','设置',saved?'主题和来源已保存。':'主题和来源已应用到当前会话；浏览器未允许保存。');}
async function readLuaFile(e){if(e.target.id!=='luaFile')return;const input=e.target,file=input.files?.[0],owner=model.dialog,hint=$('replaceHint');if(!file)return;
  if(!/\.lua$/i.test(file.name)||file.size>1024*1024){hint.textContent='请选择不超过 1 MB 的 .lua 文件。';input.value='';return;}
  try{const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());if(model.dialog!==owner||input.files?.[0]!==file)return;if(!text.trim()||text.includes('\u0000'))throw Error('empty or binary');$('replacement').value=text;hint.textContent='已读取 '+file.name+'，请预览后确认。';}
  catch{if(model.dialog!==owner||input.files?.[0]!==file)return;hint.textContent='无法读取。请选择非空的 UTF-8 Lua 文本文件。';input.value='';}
}
function currentLogs(){return selectEvents($('logQuery').value,$('logLevel').value||'all');}
function renderMonitor(){
  const label=model.busy?'运行中 · '+model.busy.label:'输出日志';$('dockLabel').textContent=label;$('monitor').title='查看'+label;$('monitor').setAttribute('aria-label',model.busy?label:'状态：查看输出日志');
  const logs=currentLogs();$('logCount').textContent=logs.length+' / '+events.length+' 条';$('clearLog').disabled=!events.length;
  if(!model.dock)return;
  const out=$('dockBody'),top=out.scrollTop;
  const pending=model.busy?`<p class="log-running">正在运行 · ${esc(model.busy.subject)} · ${esc(model.busy.label)}</p>`:'';
  out.innerHTML=pending+(logs.length?table(['时间','级别','来源','输出'],logs.map(e=>[esc(e.time),`<span class="level ${e.kind}">${levelLabels[e.kind]}</span>`,esc(e.game),esc(e.text)])):`<div class="empty">${events.length?'没有匹配日志。试试调整筛选条件。':'暂无输出。新的操作结果会显示在这里。'}</div>`);
  out.scrollTop=$('logFollow').checked?out.scrollHeight:top;
}
function logText(logs){return logs.map(e=>`[${e.time}] [${levelLabels[e.kind]}] [${e.game}] ${e.text}`).join('\r\n')+'\r\n';}
function exportLogs(){
  const entries=currentLogs();if(!entries.length){notice('当前没有可导出的日志。');return;}
  const url=URL.createObjectURL(new Blob(['\uFEFF',logText(entries)],{type:'text/plain;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download='steam-unlock-log-'+new Date().toISOString().slice(0,10)+'.txt';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);notice('已导出当前筛选的 '+entries.length+' 条日志。');
}
function bindProduct(){
  $('logQuery').addEventListener('input',renderMonitor);$('logLevel').addEventListener('change',renderMonitor);$('logFollow').addEventListener('change',renderMonitor);
  $('dialogBody').addEventListener('submit',saveSettings);$('dialogBody').addEventListener('change',readLuaFile);
  document.addEventListener('click',e=>{const link=e.target.closest('a[data-source]');if(link)event('info',findGame(link.dataset.appid)?.name||'Lua 来源','打开外部来源：'+link.dataset.source+'。');});
  setTheme();themeMedia?.addEventListener?.('change',()=>{if(preferences.theme==='system')setTheme();});
}
