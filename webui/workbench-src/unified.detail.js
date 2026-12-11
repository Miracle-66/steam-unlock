function unifiedInspector(g){
  const attention=needsUpdate(g), count=g.dlc.filter(x=>x.included).length, checked=g.checked;
  const hubBusy=model.busy?.label==='检查 Hub 快照'&&model.busy.subject===g.name;
  const blocked=!canHub();
  const hint=hubBusy?'正在检查 Hub 版本，请稍候。':blocked?`Hub Key ${keyText()}。验证后才能检查版本；社区来源不受影响。`:checked==='missing'?'Hub 没有所需版本，本地快照未变更。':checked==='update'?'Hub 有较新版本，先核对再更新。':checked==='current'?'本地快照不早于 Hub 返回版本。':attention?'本地快照待核对。默认从 Hub 检查。':'尚未检查 Hub 版本。';
  const statusText=hubBusy?'检查中':blocked?'Key 待验证':checked==='missing'?'Hub 缺版本':checked==='update'?'有新版':checked==='current'?'已核对':'未检查';
  const metrics=(items)=>`<dl class="workspace-metrics">${items.map(([title,text])=>`<div><dt>${title}</dt><dd>${text}</dd></div>`).join('')}</dl>`;
  return `<article class="maintenance" aria-label="配置">
    <header class="u-detail-head"><span class="u-detail-cover" aria-hidden="true">${g.synthetic?sampleCover(g):gameArt(g)}</span><div><h2 id="gameTitle" tabindex="-1">${esc(g.name)}</h2><div class="u-detail-meta"><span class="mono">App ID ${g.id}</span><span>Steam ${g.installed?'已安装':'未安装'}</span>${attention?'<span class="attention">快照待核对</span>':''}</div></div></header>
    <div class="maintenance-rows">
      <section class="maintenance-row snapshot-section"><div class="row-title"><span class="row-icon">${ico('refresh')}</span><h3>更新快照</h3></div><div class="row-info">${metrics([['本地快照',`<span class="mono">${esc(snapshotLabel(g.local))}</span>`],['Hub 状态',esc(statusText)]])}<p aria-live="polite">${esc(hint)}</p></div><div class="row-actions">${btn(hubBusy?'正在检查…':'从 Hub 更新','check-hub',{icon:hubBusy?'loader':'refresh',primary:true,extra:hubBusy?'disabled data-loading="true" aria-busy="true"':model.busy?'disabled':''})}${checked==='missing'&&!hubBusy?btn('查社区候选','community',{icon:'search'}):''}</div></section>
      <section class="maintenance-row"><div class="row-title"><span class="row-icon">${ico('box')}</span><h3>DLC 管理</h3></div><div class="row-info">${metrics([['纳入当前配置',`<span class="mono">${count} / ${g.dlc.length}</span>`]])}<p>${g.dlc.length?'仅统计配置记录，不代表已购买或安装。':'当前没有示例 DLC 条目。'}</p></div><div class="row-actions">${btn('管理 DLC','manage-dlc')}</div></section>
      <section class="maintenance-row lua-row"><div class="row-title"><span class="row-icon">${ico('list')}</span><h3>Lua 配置</h3></div><div class="row-info">${metrics([['当前来源',esc(g.source)],['版本模式',esc(luaModeLabel(luaMode(exampleLua(g))))]])}${sourceLinks(g)}</div><div class="row-actions">${btn('版本模式','switch-lua-mode')}${btn('编辑 Lua','lua')}${btn('替换 Lua','replace',{icon:'import'})}</div></section>
      <section class="maintenance-row"><div class="row-title"><span class="row-icon">${ico('grid')}</span><h3>创意工坊</h3></div><div class="row-info"><p>查看当前游戏的订阅项目、安装状态和文件位置。</p></div><div class="row-actions">${btn('管理 Mod','manage-workshop')}</div></section>
    </div>
  </article>`;
}
