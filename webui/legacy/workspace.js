'use strict';
/* 配置工作流和工具交互；真实文件操作由后端负责。 */
const workspace = {tool: 'utilities', selected: new Set(), target: '', plan: null, undo: '', busy: false, version: 0, queue: [], running: false, active: null};

function showTool(tool) {
  switchPage('dl');
  workspace.tool = tool;
  document.querySelectorAll('.tool-panel').forEach((p) => { p.hidden = p.id !== 'tool-' + tool; });
  $('segTool').querySelectorAll('[data-tool]').forEach((b) => b.classList.toggle('is-active', b.dataset.tool === tool));
  syncSeg($('segTool'));
  if (tool === 'diagnose') runAction(diagnose);
  if (tool === 'logs') filterLogs();
}

function repairGame(appid = '') {
  if (workspace.busy) { toast('正在处理配置，请稍候', true); return; }
  workspace.target = String(appid);
  workspace.version++;
  workspace.plan = null;
  $('packagePreview').hidden = $('packageReplaceRow').hidden = $('btnApplyPackage').hidden = true;
  $('packageTarget').hidden = $('btnClearTarget').hidden = !appid;
  $('packageTarget').textContent = 'App ID ' + appid;
  $('communityAppid').value = appid;
  $('communityCandidates').hidden = true;
  $('packageStatus').textContent = appid ? '已指定 App ID ' + appid + '，请选择它的 Lua / ZIP，或从社区获取。' : '选择 Lua / ZIP 后自动识别；确认前不会写入。';
  showTool('packages');
}

function packageBusy(busy) {
  workspace.busy = busy;
  ['btnChoosePackage','btnCommunityPackage','btnApplyPackage','btnUndoPackage','btnDemoPackage','btnClearTarget','communityAppid','packageReplace','btnSaveCommunityRepos','communityRepos'].forEach((id) => { $(id).disabled = busy; });
  $('communityCandidates').querySelectorAll('[data-candidate]').forEach((b) => { b.disabled = busy; });
}

function renderPackage(plan) {
  if (plan.error || !plan.token) throw new Error(plan.error || '预检未返回结果');
  workspace.plan = plan;
  const games = plan.games || [];
  $('packagePreview').hidden = false;
  $('packagePreview').innerHTML = games.map((g) => {
    const row = state.rows.find((r) => String(r.appid) === g.appid);
    return '<article class="package-game"><div class="package-game-head"><div><b>' + esc((row || {}).name || 'App ID ' + g.appid) + '</b><small>App ID ' + esc(g.appid) + ' · ' + esc(g.source_file || g.appid + '.lua') + '</small></div><span class="badge ' + (g.conflict ? 'warn' : 'ok') + '">' + (g.conflict ? g.changed ? '替换已有配置' : '配置相同' : '新增游戏') + '</span></div><div class="package-facts"><span>清单引用变化 <b>' + (g.changed_refs || 0) + '</b></span><span>包内清单 <b>' + (g.included || 0) + '</b></span><span>沿用缓存 <b>' + (g.cached || 0) + '</b></span><span class="' + (g.missing ? 'missing' : '') + '">缺少清单 <b>' + (g.missing || 0) + '</b></span></div></article>';
  }).join('') + ((plan.missing || []).length ? '<div class="package-warning"><b>这份文件还缺少 ' + plan.missing.length + ' 份匹配清单</b><p>可以先替换 Lua，但这不代表游戏已修复。请补充包含匹配清单的社区包。</p><details><summary>查看缺失文件</summary><div class="mono wrap">' + plan.missing.map(esc).join('<br>') + '</div></details></div>' : '<p class="hint">配置引用的清单均在包内或本地缓存中。配置是否可用仍需在 Steam 中确认。</p>');
  $('packageReplaceRow').hidden = !plan.conflicts;
  $('packageReplace').checked = !!workspace.target && !!plan.conflicts;
  $('btnApplyPackage').hidden = false;
  $('btnApplyPackage').textContent = workspace.target && plan.conflicts ? '确认替换并备份' : '确认导入';
  $('packageStatus').textContent = '识别 ' + games.length + ' 个游戏 · ' + plan.files + ' 份配置 / 清单' + (plan.ignored ? ' · 跳过 ' + plan.ignored + ' 个无关或重复文件' : '') + (plan.source ? ' · 来源 ' + plan.source : '') + '。确认前未写入。';
  if (plan.using_local_lua) $('packageStatus').textContent += ' 沿用现有 Lua，只补充它引用的清单。';
  $('packagePreview').scrollIntoView({block: 'nearest', behavior: state.motion ? 'auto' : 'smooth'});
}

async function choosePackage(file, target = workspace.target) {
  if (workspace.busy) return;
  repairGame(target);
  if (!file || !/\.(lua|zip)$/i.test(file.name)) { $('packageStatus').textContent = '请选择 .lua 或 .zip 文件。'; return; }
  if (file.size > 8 * 1024 * 1024) { $('packageStatus').textContent = '文件不能超过 8 MB。'; return; }
  packageBusy(true);
  $('packageStatus').textContent = '正在识别 ' + file.name + '…';
  try {
    const data = await new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(String(reader.result).split(',')[1]); reader.onerror = () => reject(new Error('无法读取文件')); reader.readAsDataURL(file); });
    renderPackage(await api('/api/package/preview', {data, filename: file.name, appid: target}));
  } catch (e) { $('packageStatus').textContent = e.message; log('配置预检：' + e.message, 'warn'); }
  finally { packageBusy(false); $('packageFile').value = ''; }
}

async function communityPackage() {
  if (workspace.busy) return;
  const appid = $('communityAppid').value.trim();
  if (!/^\d{1,12}$/.test(appid)) { $('packageStatus').textContent = '请输入游戏 App ID，或在游戏库点「修复」。'; return; }
  if (workspace.target && appid !== workspace.target) { $('packageStatus').textContent = 'App ID 与指定游戏不一致，请取消指定游戏后再获取。'; return; }
  workspace.plan = null;
  $('packagePreview').hidden = $('packageReplaceRow').hidden = $('btnApplyPackage').hidden = true;
  $('communityCandidates').hidden = true;
  packageBusy(true); $('packageStatus').textContent = '正在查询 App ID ' + appid + ' 的候选来源…';
  try {
    const r = await api('/api/community/search', {appid});
    if (!r.results) throw new Error(r.error || '候选查询失败');
    const kinds = {both:'Lua + 清单',lua:'仅 Lua',manifest:'仅清单',other:'其他数据'};
    $('communityCandidates').innerHTML = r.results.map((c) => '<article class="candidate-row"><div><b>' + esc(c.repo) + '</b><small>' + esc(c.status === 'found' ? (c.updated_at || '未记录更新时间') + ' · Lua ' + c.lua + ' / 清单 ' + c.manifests : c.detail) + '</small>' + (c.status === 'found' && c.kind === 'manifest' ? '<p class="hint">' + (c.local_lua ? '可使用现有 Lua 补齐匹配清单。' : '只包含清单；需要先导入该游戏 Lua。') + '</p>' : '') + '</div><span class="badge ' + (c.status === 'found' ? 'info' : '') + '">' + esc(c.status === 'found' ? kinds[c.kind] : c.status === 'absent' ? '无该游戏' : '查询失败') + '</span>' + (c.status === 'found' && c.can_preview ? '<button class="btn btn-ghost btn-sm" data-candidate="' + esc(c.candidate) + '">预检此候选</button>' : '') + '</article>').join('');
    $('communityCandidates').hidden = false;
    $('packageStatus').textContent = '查询到 ' + r.found + ' 个候选。选择来源后才下载和预检；无可用来源时可直接导入本地 Lua / ZIP。';
  }
  catch (e) { $('packageStatus').textContent = e.message; log('社区获取：' + e.message, 'warn'); }
  finally { packageBusy(false); }
}

async function previewCandidate(candidate) {
  if (workspace.busy) return;
  workspace.plan = null; $('packagePreview').hidden = $('packageReplaceRow').hidden = $('btnApplyPackage').hidden = true;
  packageBusy(true); $('packageStatus').textContent = '正在下载所选候选并核对配置…';
  try { renderPackage(await api('/api/package/community', {candidate})); }
  catch (e) { $('packageStatus').textContent = e.message; log('候选预检：' + e.message, 'warn'); }
  finally { packageBusy(false); }
}

async function loadCommunitySources() {
  const r = await api('/api/community/sources');
  if (!r.sources) throw new Error(r.error || '读取来源失败');
  $('communitySourceList').textContent = '内置：' + r.sources.filter((s) => s.builtin).map((s) => s.repo).join('、');
  $('communityRepos').value = r.sources.filter((s) => !s.builtin).map((s) => s.repo).join('\n');
}

async function saveCommunitySources() {
  if (workspace.busy) return;
  packageBusy(true);
  try { const r = await api('/api/community/sources', {repos:$('communityRepos').value.split('\n').map((s)=>s.trim()).filter(Boolean)}); if (!r.ok) throw new Error(r.error || '保存失败'); await loadCommunitySources(); $('communityCandidates').hidden = true; toast('候选来源已保存'); }
  catch (e) { $('packageStatus').textContent = e.message; }
  finally { packageBusy(false); }
}

async function applyPackage() {
  if (workspace.busy || !workspace.plan) return;
  const plan = workspace.plan, replace = $('packageReplace').checked;
  const count = plan.games.filter((g) => replace || !g.conflict).length;
  if (!count) { toast('请勾选替换已有配置', true); return; }
  packageBusy(true);
  try {
    const ok = await confirmDialog({title: replace ? '确认替换配置' : '确认导入配置', text: '即将写入 ' + count + ' 个游戏的配置。', info: ((plan.missing || []).length ? '仍有缺失清单，导入后不代表已修复。' : '') + '写入前自动备份；现有无关文件和清单缓存保留。完成后重启 Steam。', ok: replace ? '备份并替换' : '确认导入', tone: 'info'});
    if (!ok) return;
    const r = await api('/api/package/apply', {token: plan.token, replace});
    if (!r.ok) throw new Error(r.error || '导入失败');
    workspace.undo = r.undo || ''; workspace.plan = null;
    $('btnApplyPackage').hidden = $('packageReplaceRow').hidden = true;
    $('btnUndoPackage').hidden = !workspace.undo;
    $('packageStatus').textContent = r.message + (window.SU_PREVIEW ? '（离线体验，仅改变示例游戏库）' : '') + (r.undo ? '；已备份，可以撤销。' : '');
    log(r.message, 'ok'); toast('配置已导入'); await loadList();
  } catch (e) { $('packageStatus').textContent = e.message; log('导入失败：' + e.message, 'error'); }
  finally { packageBusy(false); }
}

async function undoPackage() {
  if (workspace.busy || !workspace.undo) return;
  packageBusy(true);
  try {
    const ok = await confirmDialog({title: '撤销刚才的导入', text: '恢复替换前的文件，并移除这次新建的配置。', info: '如果导入后文件有其他修改，会停止撤销以保留后续修改。', ok: '恢复原有配置', tone: 'info'});
    if (!ok) return;
    const r = await api('/api/package/undo', {undo: workspace.undo});
    if (!r.ok) throw new Error(r.error || '撤销失败');
    workspace.undo = ''; $('btnUndoPackage').hidden = true; $('packagePreview').hidden = true;
    $('packageStatus').textContent = r.message; log(r.message, 'ok'); await loadList(); toast('已恢复原有配置');
  } catch (e) { $('packageStatus').textContent = e.message; }
  finally { packageBusy(false); }
}

function downloadData(data, filename, type = 'application/zip') {
  const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
  downloadBlob(bytes, filename, type);
}

function downloadBlob(content, filename, type) {
  const url = URL.createObjectURL(new Blob([content], {type}));
  const a = document.createElement('a'); a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000);
}

function syncSelection() {
  for (const id of workspace.selected) if (!state.rows.some((r) => String(r.appid) === id)) workspace.selected.delete(id);
  const n = workspace.selected.size;
  $('selectionCount').textContent = n ? '已选 ' + n + ' 个游戏' : '未选择游戏';
  $('btnSelectionClear').hidden = !n;
  $('btnSelectionQueue').disabled = $('btnSelectionExport').disabled = !n;
}

async function exportSelection() {
  const ids = [...workspace.selected]; if (!ids.length) return;
  $('btnSelectionExport').disabled = true;
  try { const r = await api('/api/package/export', {appids: ids}); if (!r.data) throw new Error(r.error || '导出失败'); downloadData(r.data, r.filename); toast('已导出 ' + r.games.length + ' 个游戏' + (r.missing.length ? '，包内缺少部分清单' : '')); }
  finally { syncSelection(); }
}

async function diagnose() {
  $('btnDiagnose').disabled = true;
  try {
    const r = await api('/api/diagnose');
    if (!r.checks) throw new Error(r.error || '检测失败');
    $('diagnoseResults').innerHTML = r.checks.map((c) => '<div class="diagnose-row"><span class="badge ' + (c.status === 'ok' ? 'ok' : c.status === 'error' ? 'bad' : 'warn') + '">' + (c.status === 'ok' ? '就绪' : '待处理') + '</span><div><b>' + esc(c.name) + '</b><p>' + esc(c.detail) + '</p>' + (c.status !== 'ok' ? '<small>' + esc(c.next) + '</small>' : '') + '</div>' + (c.status !== 'ok' ? '<button class="btn btn-quiet btn-sm" data-diagnose-page="' + esc(c.page) + '">查看设置</button>' : '') + '</div>').join('');
  } catch (e) { $('diagnoseResults').textContent = e.message; }
  finally { $('btnDiagnose').disabled = false; }
}

function filterLogs() {
  const level = $('logFilter').value, q = $('logSearch').value.trim().toLowerCase();
  let visible = 0;
  $('logScroll').querySelectorAll('.log-line').forEach((r) => { r.hidden = (level !== 'all' && r.dataset.level !== level) || !r.textContent.toLowerCase().includes(q); if (!r.hidden) visible++; });
  $('logEmpty').hidden = !!visible;
  $('logEmpty').textContent = $('logScroll').childElementCount ? '没有匹配的记录。' : '暂无运行记录。';
}

function renderQueue() {
  const labels = {pending: '待处理', running: '准备中', done: '完成', partial: '部分完成', error: '失败'};
  $('queueCount').textContent = workspace.queue.length;
  $('queueList').innerHTML = workspace.queue.length ? workspace.queue.map((g, i) => '<div class="queue-item"><span><b>' + esc(g.name || 'App ID ' + g.appid) + '</b><small>' + esc(g.appid) + '</small></span><span class="badge ' + (g.status === 'done' ? 'ok' : ['partial','error'].includes(g.status) ? 'warn' : '') + '">' + labels[g.status] + '</span>' + (g.status !== 'running' ? '<button class="icon-btn" data-queue-remove="' + i + '" aria-label="移出队列">' + icon('x',14) + '</button>' : '') + '</div>').join('') : '<p class="hint">在游戏库勾选游戏，或粘贴 App ID 加入队列。</p>';
  $('btnQueueStart').disabled = !workspace.running && !workspace.queue.some((g) => g.status === 'pending');
  $('btnQueueStart').textContent = workspace.running ? '暂停后续任务' : '开始处理';
  $('btnQueueRetry').hidden = !workspace.queue.some((g) => ['error','partial'].includes(g.status));
}

function addQueue(ids) {
  for (const appid of ids) {
    if (workspace.queue.length >= 50) { toast('一次最多排入 50 个游戏', true); break; }
    if (!workspace.queue.some((g) => g.appid === appid)) workspace.queue.push({appid, name: (state.rows.find((r) => String(r.appid) === appid) || {}).name, status: 'pending'});
  }
  renderQueue();
}

function nextQueue() {
  if (!workspace.running || workspace.active) return;
  if (state.curJob || state.submitting) { workspace.running = false; $('queueStatus').textContent = '已有游戏正在准备；完成后可开始队列。'; renderQueue(); return; }
  const next = workspace.queue.find((g) => g.status === 'pending');
  if (!next) { workspace.running = false; $('queueStatus').textContent = '本轮队列已结束，可以重试未完成项。'; renderQueue(); return; }
  workspace.active = next; next.status = 'running';
  $('queueStatus').textContent = '正在处理 App ID ' + next.appid + '，其他项按顺序等待。'; renderQueue();
  runAction(() => go(next.appid, 'queue'));
}

function queueFinished(job) {
  if (!workspace.active || workspace.active.appid !== String(job.appid)) return;
  workspace.active.status = job.state; workspace.active = null; renderQueue();
  setTimeout(nextQueue, 200);
}

function initWorkspace() {
  bindSeg($('segTool'), (b) => showTool(b.dataset.tool));
  $('btnHomePackages').onclick = () => repairGame();
  $('btnClearTarget').onclick = () => repairGame();
  $('btnPackageLibrary').onclick = () => switchPage('lib');
  $('btnChoosePackage').onclick = () => $('packageFile').click();
  $('btnReadFile').onclick = () => $('packageFile').click();
  $('packageFile').onchange = () => choosePackage($('packageFile').files[0]);
  $('btnCommunityPackage').onclick = communityPackage;
  $('communityCandidates').onclick = (e) => { const b = e.target.closest('[data-candidate]'); if (b) previewCandidate(b.dataset.candidate); };
  $('btnSaveCommunityRepos').onclick = saveCommunitySources;
  loadCommunitySources().catch((e)=>{ $('communitySourceList').textContent = e.message; });
  $('communityAppid').onkeydown = (e) => { if (e.key === 'Enter') communityPackage(); };
  $('btnApplyPackage').onclick = applyPackage; $('btnUndoPackage').onclick = undoPackage;
  $('btnDemoPackage').hidden = !window.SU_PREVIEW;
  $('btnDemoPackage').onclick = () => { const data = window.suPreview.demoFile(); choosePackage(data, '1145350'); };
  const list = $('libList');
  list.addEventListener('dragover', (e) => {
    if (![...e.dataTransfer.types].includes('Files')) return;
    e.preventDefault(); e.dataTransfer.dropEffect = 'copy';
    const row = e.target.closest('.row');
    list.querySelectorAll('.is-drop').forEach((n) => { if (n !== row) n.classList.remove('is-drop'); });
    if (row) row.classList.add('is-drop');
  });
  list.addEventListener('dragleave', (e) => { if (!list.contains(e.relatedTarget)) list.querySelectorAll('.is-drop').forEach((n) => n.classList.remove('is-drop')); });
  list.addEventListener('drop', (e) => {
    e.preventDefault();
    list.querySelectorAll('.is-drop').forEach((n) => n.classList.remove('is-drop'));
    const target = (e.target.closest('.row') || {}).dataset?.appid || '';
    if (e.dataTransfer.files.length !== 1) { toast('请一次拖入一个 Lua 或 ZIP', true); return; }
    choosePackage(e.dataTransfer.files[0], target);
  });
  document.addEventListener('dragover', (e) => { if ([...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
  document.addEventListener('drop', (e) => { if ([...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
  $('btnSelectShown').onclick = () => { $('libList').querySelectorAll('.row').forEach((r) => workspace.selected.add(r.dataset.appid)); renderList(); };
  $('btnSelectionClear').onclick = () => { workspace.selected.clear(); renderList(); };
  $('libList').addEventListener('change', (e) => { if (!e.target.matches('[data-select-game]')) return; const id = e.target.dataset.selectGame; if (e.target.checked) workspace.selected.add(id); else workspace.selected.delete(id); e.target.closest('.row').classList.toggle('is-selected',e.target.checked); syncSelection(); });
  $('btnSelectionExport').onclick = () => runAction(exportSelection);
  $('btnSelectionQueue').onclick = () => { addQueue([...workspace.selected]); switchPage('home'); };
  $('btnQueueAdd').onclick = () => { const lines = $('batchInput').value.split(/[\n,，]+/).map((s) => s.trim()).filter(Boolean); const ids = lines.map((s) => s.match(/^\d{1,12}$/)?.[0] || s.match(/^https?:\/\/store\.steampowered\.com\/app\/(\d{1,12})(?:\/|$)/)?.[1]); if (ids.some((id) => !id)) { $('queueStatus').textContent = '请每行输入一个有效 App ID 或 Steam 商店链接。'; return; } addQueue(ids); $('batchInput').value = ''; };
  $('btnQueueStart').onclick = () => { workspace.running = !workspace.running; if (!workspace.running) $('queueStatus').textContent = '已暂停后续任务，当前任务会继续完成。'; renderQueue(); nextQueue(); };
  $('btnQueueRetry').onclick = () => { workspace.queue.forEach((g) => { if (['error','partial'].includes(g.status)) g.status = 'pending'; }); renderQueue(); };
  $('queueList').onclick = (e) => { const b = e.target.closest('[data-queue-remove]'); if (b) { workspace.queue.splice(Number(b.dataset.queueRemove),1); renderQueue(); } };
  $('btnDiagnose').onclick = diagnose;
  $('diagnoseResults').onclick = (e) => { const b = e.target.closest('[data-diagnose-page]'); if (b) switchPage(b.dataset.diagnosePage); };
  $('logFilter').onchange = $('logSearch').oninput = filterLogs;
  $('btnExportLog').onclick = () => { const text = [...$('logScroll').children].filter((r) => !r.hidden).map((r) => r.textContent).join('\r\n'); downloadBlob(text, 'steam-unlock-log.txt', 'text/plain;charset=utf-8'); };
  document.addEventListener('pointermove', (e) => {
    if (state.motion || matchMedia('(prefers-reduced-motion: reduce)').matches || e.pointerType !== 'mouse') return;
    const card = e.target.closest('.is-grid .row'); if (!card) return;
    const r = card.getBoundingClientRect(); card.style.setProperty('--tilt-x', ((e.clientY-r.top)/r.height-.5)*-1.8 + 'deg'); card.style.setProperty('--tilt-y', ((e.clientX-r.left)/r.width-.5)*1.8 + 'deg');
  });
  document.addEventListener('pointerout', (e) => { const card = e.target.closest('.is-grid .row'); if (card && !card.contains(e.relatedTarget)) { card.style.removeProperty('--tilt-x'); card.style.removeProperty('--tilt-y'); } });
  renderQueue(); syncSelection(); filterLogs();
}
