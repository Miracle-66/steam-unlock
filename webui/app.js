'use strict';
/* Steam Unlock 前端逻辑：只做取数、渲染和交互，业务全部在后端 agent.py。 */

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const KEY_URL = 'https://manifesthub2.filegear-sg.me';

const state = {
  health: null,
  rows: [],
  filter: 'all',
  sort: 'recent',
  search: '',
  metaDone: new Set(),
  curJob: null,
  jobFrom: null,
  clientJob: null,
  logAuto: true,
  logOpen: false,
  logLines: 0,
  page: 'home',
  tr: { results: [], detail: null, job: null, done: [] },
  watch: null,
};

/* ───────────────────────── 网络 ───────────────────────── */

async function api(path, body) {
  const opt = { method: body === undefined ? 'GET' : 'POST', headers: {} };
  if (body !== undefined) {
    opt.headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(body);
  }
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({ error: 'HTTP ' + r.status }));
  return data;
}

function report(level, message) {
  try {
    fetch('/api/client-log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ level: level, message: String(message) }),
    });
  } catch (e) { /* 日志回传失败就算了 */ }
}

window.addEventListener('error', (e) => {
  report('error', (e.message || 'unknown') + ' @ ' + (e.filename || '') + ':' + e.lineno);
});
window.addEventListener('unhandledrejection', (e) => {
  report('error', 'unhandled: ' + (e.reason && e.reason.stack ? e.reason.stack : e.reason));
});

/* ───────────────────────── 小工具 ───────────────────────── */

function humanSize(n) {
  let v = Number(n) || 0;
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return (i === 0 ? v : v.toFixed(1)) + ' ' + units[i];
}

function agoText(ts) {
  const s = Math.max(0, Math.round(Date.now() / 1000 - (Number(ts) || 0)));
  if (s < 60) return '刚刚';
  if (s < 3600) return Math.round(s / 60) + ' 分钟前';
  if (s < 86400) return Math.round(s / 3600) + ' 小时前';
  return Math.round(s / 86400) + ' 天前';
}

function lineLevel(t) {
  if (/\[警告\]|警告/.test(t)) return 'warn';
  if (/失败|出错|错误|被拒绝|找不到|无法/.test(t)) return 'error';
  if (/完成|已写入|已保存|已是最新|已关闭/.test(t)) return 'ok';
  return 'info';
}

function hydrateIcons(root) {
  (root || document).querySelectorAll('[data-ico]').forEach((el) => {
    el.innerHTML = icon(el.dataset.ico, Number(el.dataset.size) || 18);
  });
}

function syncSeg(seg) {
  const act = seg && seg.querySelector('.seg-btn.is-active');
  const ind = seg && seg.querySelector('.seg-ind');
  if (!act || !ind) return;
  ind.style.width = act.offsetWidth + 'px';
  ind.style.transform = 'translateX(' + (act.offsetLeft - 3) + 'px)';
}

function syncAllSegs() {
  document.querySelectorAll('.seg').forEach(syncSeg);
}

function bindSeg(seg, onPick) {
  seg.addEventListener('click', (e) => {
    const b = e.target.closest('.seg-btn');
    if (!b || b.classList.contains('is-active')) return;
    seg.querySelectorAll('.seg-btn').forEach((x) => x.classList.toggle('is-active', x === b));
    syncSeg(seg);
    onPick(b);
  });
}

function setBadge(el, text, tone) {
  el.className = 'badge ' + (tone || '');
  el.textContent = text;
}

function setDot(el, tone) {
  el.className = 'dot ' + (tone || '');
}

/* ───────────────────────── 日志 Dock ───────────────────────── */

function setDock(open) {
  state.logOpen = !!open;
  $('logdock').classList.toggle('is-open', state.logOpen);
  $('btnExpand').innerHTML = icon(state.logOpen ? 'chevronDown' : 'chevronUp', 16);
}

function log(text, level) {
  if (!text) return;
  const box = $('logScroll');
  const frag = document.createDocumentFragment();
  let reveal = false;
  String(text).split('\n').forEach((ln) => {
    if (!ln.trim()) return;
    const lv = level || lineLevel(ln);
    if (lv === 'warn' || lv === 'error') reveal = true;
    const row = document.createElement('span');
    row.className = 'log-line ' + lv;
    const ts = document.createElement('span');
    ts.className = 'ts';
    ts.textContent = new Date().toTimeString().slice(0, 8);
    row.appendChild(ts);
    row.appendChild(document.createTextNode(ln));
    frag.appendChild(row);
    state.logLines++;
  });
  box.appendChild(frag);
  while (box.childElementCount > 3000) box.removeChild(box.firstElementChild);
  $('logCount').textContent = state.logLines + ' 行';
  if (reveal && !state.logOpen) setDock(true);
  if (state.logAuto) box.scrollTop = box.scrollHeight;
}

function clearLog() {
  $('logScroll').textContent = '';
  state.logLines = 0;
  $('logCount').textContent = '0 行';
}

function copyLog() {
  const txt = Array.from($('logScroll').childElementCount
    ? $('logScroll').children : []).map((n) => n.textContent).join('\n');
  const done = () => toast('日志已复制');
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(done, () => fallbackCopy(txt, done));
  } else {
    fallbackCopy(txt, done);
  }
}

function fallbackCopy(txt, done) {
  const ta = document.createElement('textarea');
  ta.value = txt;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand('copy'); done(); } catch (e) { toast('复制失败', true); }
  ta.remove();
}

/* ───────────────────────── 提示 / 弹层 ───────────────────────── */

function toast(text, bad) {
  const el = document.createElement('div');
  el.className = 'toast' + (bad ? ' bad' : '');
  el.innerHTML = icon(bad ? 'xCircle' : 'checkCircle', 16);
  el.appendChild(document.createTextNode(text));
  $('toasts').appendChild(el);
  setTimeout(() => {
    el.classList.add('out');
    setTimeout(() => el.remove(), 220);
  }, 2200);
}

let modalResolve = null;

function confirmDialog(o) {
  return new Promise((resolve) => {
    $('modalIco').className = 'modal-ico ' + (o.tone || 'warn');
    $('modalIco').innerHTML = icon(o.tone === 'bad' ? 'trash' : (o.tone === 'info' ? 'info' : 'alert'), 20);
    $('modalTitle').textContent = o.title || '';
    $('modalText').textContent = o.text || '';
    $('modalInfo').textContent = o.info || '';
    $('modalOk').textContent = o.ok || '确定';
    $('modalOk').className = 'btn ' + (o.tone === 'bad' ? 'btn-danger' : 'btn-primary');
    $('modal').classList.add('is-open');
    modalResolve = resolve;
    $('modalOk').focus();
  });
}

function closeModal(v) {
  $('modal').classList.remove('is-open');
  const r = modalResolve;
  modalResolve = null;
  if (r) r(v);
}

/* ───────────────────────── 主页：状态 ───────────────────────── */

function kernelStatus(k) {
  const files = k.files || [];
  if (!files.length) return ['未安装', 'bad'];
  if (k.ready) return [k.cfg ? '已就绪 · 已冻结更新' : '已就绪', 'ok'];
  if (!files.some((f) => f.present)) return ['未安装', 'bad'];
  return ['需要修复', 'warn'];
}

function fileState(f) {
  if (!f.present) return ['缺失', 'bad'];
  if (f.same === false) return ['需修复', 'warn'];
  if (f.payload_missing) return ['安装包缺失', 'warn'];
  return ['就位', 'ok'];
}

function renderFiles(k) {
  const items = (k.files || []).map((f) => [f.name, fileState(f)]);
  items.push(['steam.cfg', k.cfg ? ['已冻结', 'ok'] : ['未写入', 'warn']]);
  $('fileList').innerHTML = items.map(([name, [text, tone]]) =>
    '<li><i class="dot ' + tone + '"></i><span class="fname">' + esc(name) + '</span>'
    + '<span class="fstate">' + esc(text) + '</span></li>').join('');
}

function renderClient(c) {
  const t = c.target || {};
  const btn = $('btnClient');
  const back = $('btnRollback');
  if (!t.packages || !t.packages.length) {
    $('vClient').textContent = '客户端版本：安装包里没有附带清单';
    btn.disabled = true;
    back.disabled = true;
    return;
  }
  const mb = Math.round((t.total_bytes || 0) / 1048576);
  const same = !!c.current && c.current === t.version;
  if (same) {
    $('vClient').textContent = '客户端版本：' + t.built + '（已是目标版本）';
  } else if (c.current) {
    $('vClient').textContent = '客户端版本：' + (c.current_built || c.current)
      + ' → 目标 ' + t.built + '（约 ' + mb + ' MB）';
  } else {
    $('vClient').textContent = '客户端版本：未知 → 目标 ' + t.built + '（约 ' + mb + ' MB）';
  }
  btn.disabled = !!state.clientJob;
  back.disabled = !c.backup || !!state.clientJob;
}

function renderKey(ks) {
  const masked = ks.masked || '—';
  const saved = ks.age_h != null ? '保存于 ' + ks.age_h + ' 小时前' : '—';
  if (!ks.has_key) {
    setBadge($('bKey'), '未设置', 'bad');
    $('vKey').textContent = '未设置';
    $('vKeyTime').textContent = '—';
  } else if (ks.valid === false) {
    setBadge($('bKey'), '已过期', 'bad');
    $('vKey').textContent = masked;
    $('vKeyTime').textContent = saved + ' · 需要重新获取';
  } else if (ks.valid === true) {
    const left = Math.max(0, Math.round((24 - (ks.age_h || 0)) * 10) / 10);
    setBadge($('bKey'), '有效 · 剩 ' + left + 'h', 'ok');
    $('vKey').textContent = masked;
    $('vKeyTime').textContent = saved + ' · 有效期 24 小时';
  } else {
    setBadge($('bKey'), '未校验', 'warn');
    $('vKey').textContent = masked;
    $('vKeyTime').textContent = ks.msg || saved;
  }
}

function renderHealth(d) {
  state.health = d;
  setDot($('svcDot'), 'ok');
  $('svcText').textContent = '服务运行中';

  const ok = !!d.steam_ok;
  $('vDir').textContent = d.steam_dir || '未检测到';
  $('vDir').style.color = ok ? '' : 'var(--bad)';
  $('dirRow').hidden = ok;
  if (!ok && !$('dirInput').value) $('dirInput').value = d.steam_dir || '';

  setDot($('dAdmin'), d.admin ? 'ok' : 'warn');
  $('bAdmin').textContent = d.admin ? '管理员权限' : '普通用户';
  setDot($('dSteam'), d.steam_running ? 'info' : '');
  $('bSteam').textContent = d.steam_running ? 'Steam 运行中' : 'Steam 未运行';

  const k = d.kernel || {};
  const [text, tone] = kernelStatus(k);
  setBadge($('bKernel'), text, tone);
  $('tgCfg').setAttribute('aria-checked', k.cfg ? 'false' : 'true');
  renderFiles(k);
  renderClient(d.client || {});
  renderKey(d.key || {});
}

async function refreshHealth() {
  try {
    renderHealth(await api('/api/health'));
  } catch (e) {
    setDot($('svcDot'), 'bad');
    $('svcText').textContent = '状态异常';
  }
}

/* ───────────────────────── 主页：动作 ───────────────────────── */

function toggleSwitch(el) {
  el.setAttribute('aria-checked', el.getAttribute('aria-checked') === 'true' ? 'false' : 'true');
}

async function installKernel() {
  const b = $('btnKernel');
  b.disabled = true;
  $('btnKernelText').textContent = '安装中…';
  log('正在安装内核…');
  try {
    const r = await api('/api/install-kernel', {
      write_cfg: $('tgCfg').getAttribute('aria-checked') === 'true',
      close_steam: $('tgKill').getAttribute('aria-checked') === 'true',
    });
    log((r.steps || []).join('\n'), r.ok ? null : 'error');
    if (r.ok) toast('内核安装完成');
  } catch (e) {
    log('安装内核出错：' + e, 'error');
  }
  b.disabled = false;
  $('btnKernelText').textContent = '安装 / 修复内核';
  refreshHealth();
}

async function saveKey() {
  const v = $('keyInput').value.trim();
  if (!v) return;
  $('btnKey').disabled = true;
  log('正在校验 Key…');
  try {
    const r = await api('/api/key', { apikey: v });
    log(r.msg || '', r.ok ? null : 'error');
    if (r.ok) { $('keyInput').value = ''; toast('Key 已保存'); }
  } catch (e) {
    log('保存 Key 出错：' + e, 'error');
  }
  $('btnKey').disabled = false;
  refreshHealth();
}

async function saveDir() {
  const v = $('dirInput').value.trim();
  if (!v) return;
  $('btnDir').disabled = true;
  try {
    const r = await api('/api/steam-dir', { steam_dir: v });
    log(r.msg || '', r.ok ? null : 'error');
  } catch (e) {
    log('设置目录出错：' + e, 'error');
  }
  $('btnDir').disabled = false;
  refreshHealth();
}

function showResult(html, tone) {
  const el = $('result');
  el.hidden = false;
  el.className = 'result ' + (tone || 'info');
  $('resultIco').innerHTML = icon(tone === 'ok' ? 'checkCircle' : (tone === 'bad' ? 'xCircle' : 'info'), 17);
  $('resultText').innerHTML = html;
}

function setProgress(id, pct) {
  const el = $(id);
  el.hidden = false;
  if (pct == null) {
    el.classList.add('indet');
    el.firstElementChild.style.width = '';
  } else {
    el.classList.remove('indet');
    el.firstElementChild.style.width = Math.max(0, Math.min(100, pct)) + '%';
  }
}

function hideProgress(id) {
  const el = $(id);
  el.hidden = true;
  el.classList.remove('indet');
  el.firstElementChild.style.width = '0%';
}

async function go() {
  const v = $('appInput').value.trim();
  if (!v) return;
  if (state.curJob) {
    log('已有任务在进行，请等它结束。', 'error');
    return;
  }
  let r;
  try {
    r = await api('/api/unlock', { target: v });
  } catch (e) {
    log('提交失败：' + e, 'error');
    return;
  }
  if (r.error) {
    setBadge($('bJob'), '失败', 'bad');
    showResult(esc('无法开始：' + r.error), 'bad');
    log(r.error, 'error');
    return;
  }
  state.curJob = r.job;
  state.jobFrom = 'add';
  $('btnGo').disabled = true;
  setBadge($('bJob'), '进行中', 'info');
  showResult(esc('正在处理 appid ' + r.appid + ' …'), 'info');
  setProgress('addProgress', null);
  log('已提交任务 appid=' + r.appid);
  setDock(true);
  pollJob(r.job);
}

async function pollJob(jid) {
  for (;;) {
    await sleep(800);
    let j;
    try {
      j = await api('/api/job?id=' + jid);
    } catch (e) {
      continue;
    }
    if (j.state === 'running') continue;
    finishJob(j);
    return;
  }
}

function finishJob(j) {
  state.curJob = null;
  const fromManage = state.jobFrom === 'manage';
  state.jobFrom = null;
  hideProgress('addProgress');
  if (!fromManage) $('btnGo').disabled = false;
  log((j.log || []).join('\n'));
  const s = j.summary || {};
  if (j.state === 'error') {
    log('失败：' + j.error, 'error');
    if (fromManage) {
      setRowBusy(j.appid, false);
      loadList();
    } else {
      setBadge($('bJob'), '失败', 'bad');
      showResult(esc('失败：' + j.error), 'bad');
    }
    return;
  }
  if (fromManage) {
    setRowBusy(j.appid, false);
    log('appid ' + j.appid + ' 更新完成：清单 ' + s.ok + '/' + s.total
      + '，耗时 ' + s.elapsed + 's');
    toast('更新完成');
    loadList();
    return;
  }
  const i = s.inspect || {};
  setBadge($('bJob'), '完成', 'ok');
  showResult(
    '<b>完成</b> · 清单 ' + esc(s.ok) + '/' + esc(s.total) + ' · 耗时 ' + esc(s.elapsed) + 's<br>'
    + 'lua ' + (i.lua ? '<b>已写入</b>' : '<b>未生成</b>')
    + ' · 清单落盘 ' + esc(i.manifests) + '/' + esc(i.depots)
    + (i.installed ? ' · <b>游戏已安装</b>' : '')
    + '<br><span class="dim">重启 Steam 后在库里点安装即可。</span>', 'ok');
  toast('入库完成');
  refreshHealth();
}

/* ───────────────────────── 客户端版本 ───────────────────────── */

async function restoreClient() {
  if (state.clientJob) return;
  const ok = await confirmDialog({
    title: '回退到 2026-05 客户端',
    text: '会从 Steam 官方 CDN 下载 2026-05 稳定版客户端包，覆盖当前 Steam 目录。',
    info: '被改写的文件会先备份到程序目录的 backup/ 里，可以回滚。'
      + 'Steam 必须已完全退出，否则文件被占用会写入失败。',
    ok: '下载并覆盖',
    tone: 'warn',
  });
  if (!ok) return;
  const h = state.health || {};
  if (h.steam_running) {
    log('Steam 正在运行，请先完全退出（托盘右键 → 退出）再点。', 'error');
    return;
  }
  if (!h.admin) {
    log('需要管理员权限才能写入 Steam 目录。', 'error');
    return;
  }
  const r = await api('/api/client-restore', {});
  if (!r.job) {
    log('启动失败：' + (r.error || '未知错误'), 'error');
    return;
  }
  state.clientJob = r.job;
  $('btnClient').disabled = true;
  $('btnRollback').disabled = true;
  setProgress('clientProgress', 0);
  log('已开始拉取客户端包…');
  pollClient(r.job);
}

async function pollClient(jid) {
  for (;;) {
    await sleep(700);
    let j;
    try {
      j = await api('/api/job?id=' + jid);
    } catch (e) {
      continue;
    }
    if (j.state === 'running') {
      const total = j.total || 0;
      const done = (j.progress || {}).done || 0;
      const pct = total ? Math.round(done * 100 / total) : null;
      if (pct != null) {
        setProgress('clientProgress', pct);
        $('btnClientText').textContent = '下载中 ' + pct + '%';
      }
      continue;
    }
    state.clientJob = null;
    hideProgress('clientProgress');
    $('btnClientText').textContent = '回退到 2026-05 客户端';
    log((j.log || []).join('\n'), j.state === 'error' ? 'error' : null);
    if (j.state === 'error') log('失败：' + j.error, 'error');
    else toast('客户端已回退到 2026-05');
    refreshHealth();
    return;
  }
}

async function rollbackClient() {
  const ok = await confirmDialog({
    title: '回滚客户端',
    text: '把最近一次备份的文件覆盖回 Steam 目录。',
    info: 'Steam 必须已完全退出。',
    ok: '回滚',
    tone: 'warn',
  });
  if (!ok) return;
  $('btnRollback').disabled = true;
  log('正在回滚…');
  try {
    const r = await api('/api/client-rollback', {});
    log((r.steps || []).join('\n'), r.ok ? null : 'error');
    if (r.ok) toast('已回滚');
  } catch (e) {
    log('回滚出错：' + e, 'error');
  }
  refreshHealth();
}

/* ───────────────────────── 游戏库 ───────────────────────── */

function matchRow(r) {
  if (state.filter === 'installed') return !!r.installed;
  if (state.filter === 'missing') return !r.installed;
  if (state.filter === 'todo') return (r.manifests || 0) < (r.depots || 0);
  return true;
}

function searchRow(r) {
  const q = state.search.trim().toLowerCase();
  if (!q) return true;
  return String(r.name || '').toLowerCase().includes(q) || String(r.appid).includes(q);
}

function sortRows(rows) {
  if (state.sort === 'name') {
    return rows.slice().sort((a, b) => {
      const an = (a.name || '未命名游戏').toLowerCase();
      const bn = (b.name || '未命名游戏').toLowerCase();
      return an < bn ? -1 : (an > bn ? 1 : String(a.appid).localeCompare(String(b.appid)));
    });
  }
  if (state.sort === 'size') {
    return rows.slice().sort((a, b) => (((b.acf || {}).size || 0) - ((a.acf || {}).size || 0)));
  }
  return rows.slice().sort((a, b) => (b.mtime || 0) - (a.mtime || 0));
}

function rowHtml(r) {
  const cover = r.cover
    ? '<img class="row-cover" src="' + esc(r.cover) + '" alt="" loading="lazy">'
    : '<div class="row-cover-ph">' + icon('image', 20) + '</div>';
  const parts = ['App ID ' + r.appid, '密钥 ' + (r.depots || 0) + ' 个',
    '清单 ' + (r.manifests || 0) + '/' + (r.depots || 0)];
  if (r.installed) parts.push('已装 ' + humanSize((r.acf || {}).size));
  const busy = state.curJob && state.jobFrom === 'manage' && state.busyAppid === r.appid;
  return '<div class="row' + (busy ? ' is-busy' : '') + '" data-appid="' + esc(r.appid) + '">'
    + cover
    + '<div class="row-main"><div class="row-title">' + esc(r.name || '未命名游戏') + '</div>'
    + '<div class="row-meta">' + esc(parts.join(' · ')) + '</div></div>'
    + '<div class="row-side"><span class="badge ' + (r.installed ? 'ok' : '') + '">'
    + (r.installed ? '已安装' : '未安装') + '</span>'
    + '<div class="row-actions">'
    + '<button class="btn btn-quiet btn-sm" data-act="trainer">' + icon('download', 14) + '修改器</button>'
    + '<button class="btn btn-quiet btn-sm" data-act="update">' + icon('refresh', 14)
    + (busy ? '更新中…' : '更新') + '</button>'
    + '<button class="btn btn-danger btn-sm" data-act="remove">' + icon('trash', 14) + '移除</button>'
    + '</div></div></div>';
}

function counts() {
  const rows = state.rows;
  return {
    all: rows.length,
    installed: rows.filter((r) => r.installed).length,
    missing: rows.filter((r) => !r.installed).length,
    todo: rows.filter((r) => (r.manifests || 0) < (r.depots || 0)).length,
  };
}

function renderList() {
  const c = counts();
  const labels = { all: '全部', installed: '已安装', missing: '未安装', todo: '待补全' };
  $('segFilter').querySelectorAll('.seg-btn').forEach((b) => {
    b.textContent = labels[b.dataset.filter] + ' ' + c[b.dataset.filter];
  });
  $('stAll').textContent = c.all;
  $('stInstalled').textContent = c.installed;
  $('stTodo').textContent = c.todo;
  $('libSummary').textContent = c.all ? c.all + ' 个游戏 · ' + c.installed + ' 已安装' : '—';
  $('libBar').toggleAttribute('disabled', !c.all);

  const shown = sortRows(state.rows.filter((r) => matchRow(r) && searchRow(r)));
  $('libList').innerHTML = shown.map(rowHtml).join('');
  const empty = $('libEmpty');
  empty.hidden = shown.length > 0;
  if (!shown.length) {
    $('libEmptyText').textContent = !c.all
      ? '还没有入库任何游戏。到「主页」贴个链接就能添加。'
      : (state.search.trim() ? '没有匹配「' + state.search.trim() + '」的游戏。' : '这个筛选下没有游戏。');
  }
  syncAllSegs();
}

function showSkeleton() {
  $('libList').innerHTML = '<div class="skeleton">'
    + '<div class="sk"></div><div class="sk"></div><div class="sk"></div></div>';
  $('libEmpty').hidden = true;
  $('libSummary').textContent = '读取中…';
}

async function loadList() {
  showSkeleton();
  try {
    state.rows = (await api('/api/list')) || [];
    state.metaDone.clear();
    renderList();
    fetchMetaLoop(0);
  } catch (e) {
    state.rows = [];
    renderList();
    log('读取已入库列表失败：' + e, 'error');
  }
}

async function fetchMetaLoop(round) {
  if (round > 8) return;
  const todo = state.rows
    .filter((r) => r.appid && (!r.name || !r.cover))
    .map((r) => String(r.appid))
    .filter((a) => !state.metaDone.has(a));
  if (!todo.length) return;
  let meta;
  try {
    meta = await api('/api/meta?appids=' + todo.slice(0, 12).join(','));
  } catch (e) {
    return;
  }
  if (!meta) return;
  let changed = false;
  Object.keys(meta).forEach((appid) => {
    state.metaDone.add(appid);
    const info = meta[appid] || {};
    const row = state.rows.find((r) => String(r.appid) === String(appid));
    if (!row) return;
    if (info.name && info.name !== row.name) { row.name = info.name; changed = true; }
    if (info.cover && info.cover !== row.cover) { row.cover = info.cover; changed = true; }
  });
  if (changed) renderList();
  fetchMetaLoop(round + 1);
}

function setRowBusy(appid, busy) {
  state.busyAppid = busy ? String(appid) : null;
  const row = $('libList').querySelector('[data-appid="' + CSS.escape(String(appid)) + '"]');
  if (row) {
    row.classList.toggle('is-busy', !!busy);
    const b = row.querySelector('[data-act="update"]');
    if (b) b.lastChild.textContent = busy ? '更新中…' : '更新';
  }
}

async function updateGame(appid) {
  if (state.curJob) {
    log('已有任务在进行，请等它结束。', 'error');
    return;
  }
  const r = await api('/api/unlock', { target: appid });
  if (r.error) {
    log(r.error, 'error');
    return;
  }
  state.curJob = r.job;
  state.jobFrom = 'manage';
  setRowBusy(appid, true);
  log('已提交更新任务 appid=' + r.appid);
  pollJob(r.job);
}

async function removeGame(appid) {
  if (state.curJob) {
    log('已有任务在进行，请等它结束。', 'error');
    return;
  }
  const ok = await confirmDialog({
    title: '移除游戏',
    text: '确定移除 appid ' + appid + ' 吗？',
    info: '会删除它的 lua 授权文件，已下载的清单保留。重启 Steam 后生效。',
    ok: '移除',
    tone: 'bad',
  });
  if (!ok) return;
  setRowBusy(appid, true);
  log('正在移除 appid ' + appid + ' …');
  try {
    const r = await api('/api/remove', { appid: appid });
    log((r.steps || []).join('\n'), r.ok ? null : 'error');
    if (r.ok) toast('已移除');
  } catch (e) {
    log('移除出错：' + e, 'error');
  }
  loadList();
  refreshHealth();
}

/* ───────────────────────── 修改器 / 下载 ───────────────────────── */

function kindLabel(kind) {
  if (kind === 'zip') return '压缩包 · 下载后自动解压';
  if (kind === 'exe') return '可执行文件';
  if (kind === 'archive') return '压缩包 · 需自行解压';
  return kind || '未知类型';
}

function showTrEmpty(text) {
  $('trEmpty').hidden = false;
  $('trEmptyText').textContent = text;
}

function renderTrResults() {
  const rows = state.tr.results;
  $('trResults').innerHTML = rows.map((r, i) =>
    '<div class="trow" data-i="' + i + '">'
    + '<div class="trow-main"><div class="trow-title">' + esc(r.title) + '</div>'
    + '<div class="trow-meta">' + esc(r.url) + '</div></div>'
    + '<button class="btn btn-ghost btn-sm" data-act="detail">' + icon('list', 14) + '查看文件</button>'
    + '</div>').join('');
  if (rows.length) $('trEmpty').hidden = true;
  else showTrEmpty('没有命中「' + $('trInput').value.trim() + '」，换个英文名试试。');
}

function renderTrDetail() {
  const d = state.tr.detail;
  const box = $('trFiles');
  if (!d) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  box.hidden = false;
  const head = '<div class="sub-label">' + esc(d.title)
    + (d.version ? ' · ' + esc(d.version) : '') + '</div>';
  if (!d.files.length) {
    box.innerHTML = head + '<p class="hint">这个页面里没找到可下载的文件。</p>';
    return;
  }
  box.innerHTML = head + '<div class="tlist">' + d.files.map((f, k) =>
    '<div class="trow"><div class="trow-main"><div class="trow-title">' + esc(f.name) + '</div>'
    + '<div class="trow-meta">' + esc(kindLabel(f.kind)) + '</div></div>'
    + '<button class="btn btn-primary btn-sm" data-act="get" data-pick="' + k + '">'
    + icon('download', 14) + '下载</button></div>').join('') + '</div>';
}

async function trainerSearch() {
  const q = $('trInput').value.trim();
  if (!q) return;
  if (state.tr.job) {
    log('已有下载在进行，请等它结束。', 'error');
    return;
  }
  $('btnTrSearch').disabled = true;
  setBadge($('bTrainer'), '搜索中', 'info');
  state.tr.detail = null;
  renderTrDetail();
  $('trResults').innerHTML = '';
  $('trEmpty').hidden = true;
  let r;
  try {
    r = await api('/api/trainer-search?q=' + encodeURIComponent(q));
  } catch (e) {
    r = { error: String(e) };
  }
  $('btnTrSearch').disabled = false;
  if (r.error) {
    state.tr.results = [];
    setBadge($('bTrainer'), '失败', 'bad');
    showTrEmpty('搜索失败：' + r.error);
    log('修改器搜索失败：' + r.error, 'error');
    return;
  }
  state.tr.results = r.results || [];
  setBadge($('bTrainer'), '命中 ' + state.tr.results.length,
    state.tr.results.length ? 'ok' : 'warn');
  renderTrResults();
}

async function trainerDetail(i) {
  const r = state.tr.results[i];
  if (!r) return;
  setBadge($('bTrainer'), '解析中', 'info');
  log('正在解析「' + r.title + '」的下载列表…');
  let d;
  try {
    d = await api('/api/trainer-detail?url=' + encodeURIComponent(r.url));
  } catch (e) {
    d = { error: String(e) };
  }
  if (d.error) {
    setBadge($('bTrainer'), '失败', 'bad');
    log('解析失败：' + d.error, 'error');
    return;
  }
  state.tr.detail = {
    url: r.url,
    title: d.title || r.title,
    version: d.version || '',
    files: d.downloads || [],
  };
  renderTrDetail();
  setBadge($('bTrainer'), '已解析', 'ok');
}

async function trainerGet(pick) {
  const d = state.tr.detail;
  if (!d || !d.files.length) return;
  if (state.tr.job) {
    log('已有下载在进行，请等它结束。', 'error');
    return;
  }
  const f = d.files[pick] || d.files[0];
  let r;
  try {
    r = await api('/api/trainer-get', { url: d.url, pick: pick });
  } catch (e) {
    r = { error: String(e) };
  }
  if (!r || !r.job) {
    setBadge($('bTrainer'), '失败', 'bad');
    log('下载启动失败：' + ((r && r.error) || '未知错误'), 'error');
    return;
  }
  state.tr.job = r.job;
  setBadge($('bTrainer'), '下载中', 'info');
  setProgress('trProgress', null);
  log('开始下载 ' + f.name);
  pollTrainer(r.job);
}

async function pollTrainer(jid) {
  for (;;) {
    await sleep(600);
    let j;
    try {
      j = await api('/api/job?id=' + jid);
    } catch (e) {
      continue;
    }
    if (j.state === 'running') {
      const total = j.total || 0;
      const done = (j.progress || {}).done || 0;
      if (total) {
        const pct = Math.round(done * 100 / total);
        setProgress('trProgress', pct);
        setBadge($('bTrainer'), '下载中 ' + pct + '%', 'info');
      }
      continue;
    }
    state.tr.job = null;
    hideProgress('trProgress');
    log((j.log || []).join('\n'), j.state === 'error' ? 'error' : null);
    if (j.state === 'error') {
      setBadge($('bTrainer'), '失败', 'bad');
      log('下载失败：' + j.error, 'error');
    } else {
      setBadge($('bTrainer'), '完成', 'ok');
      toast('修改器已下载');
      loadTrainers();
    }
    return;
  }
}

async function loadTrainers() {
  let rows;
  try {
    rows = await api('/api/trainer-list');
  } catch (e) {
    rows = [];
    log('读取已下载列表失败：' + e, 'error');
  }
  state.tr.done = Array.isArray(rows) ? rows : [];
  renderTrDone();
}

function renderTrDone() {
  const rows = state.tr.done;
  $('trDoneSum').textContent = rows.length ? rows.length + ' 个' : '0';
  $('trDone').innerHTML = rows.map((r) =>
    '<div class="trow" data-name="' + esc(r.name) + '">'
    + '<div class="trow-main"><div class="trow-title">' + esc(r.name) + '</div>'
    + '<div class="trow-meta">'
    + esc(humanSize(r.size) + ' · ' + r.files + ' 个文件 · ' + agoText(r.mtime))
    + '</div></div>'
    + '<button class="btn btn-quiet btn-sm" data-act="open">' + icon('folder', 14) + '打开</button>'
    + '<button class="btn btn-danger btn-sm" data-act="del">' + icon('trash', 14) + '删除</button>'
    + '</div>').join('');
  $('trDoneEmpty').hidden = rows.length > 0;
}

async function openTrainer(name) {
  const r = await api('/api/trainer-open', { name: name });
  if (!r.ok) log(r.msg || '打开失败', 'error');
}

async function removeTrainer(name) {
  const ok = await confirmDialog({
    title: '删除修改器',
    text: '确定删除「' + name + '」吗？',
    info: '会删掉程序目录 trainers/ 下的整个文件夹，无法恢复。',
    ok: '删除',
    tone: 'bad',
  });
  if (!ok) return;
  try {
    const r = await api('/api/trainer-remove', { name: name });
    log((r.steps || []).join('\n'), r.ok ? null : 'error');
    if (r.ok) toast('已删除');
  } catch (e) {
    log('删除出错：' + e, 'error');
  }
  loadTrainers();
}

function openTrainerFor(row) {
  const name = row && row.name ? row.name : String((row && row.appid) || '');
  switchPage('dl');
  $('trInput').value = name;
  if (name) trainerSearch();
}

/* ───────────────────────── 工坊自动修补 ───────────────────────── */

async function refreshWorkshop() {
  let d;
  try {
    d = await api('/api/workshop-watch');
  } catch (e) {
    return;
  }
  state.watch = d || {};
  renderWorkshop();
}

function renderWorkshop() {
  const d = state.watch || {};
  $('tgWatch').setAttribute('aria-checked', d.enabled ? 'true' : 'false');
  if (!d.running) setBadge($('bWatch'), '未启动', 'warn');
  else setBadge($('bWatch'), d.enabled ? '监听中' : '已暂停', d.enabled ? 'ok' : '');
  $('wFixed').textContent = d.fixed || 0;
  $('wFailed').textContent = d.failed || 0;
  $('wScans').textContent = d.scans || 0;
  const ev = (d.events || []).slice(-12).reverse();
  $('wEvents').innerHTML = ev.length ? ev.map((e) => {
    const extra = [e.app ? 'app ' + e.app : '', e.depot ? 'depot ' + e.depot : '',
      e.attempt ? '第 ' + e.attempt + ' 次' : '', e.why || ''].filter(Boolean).join(' · ');
    return '<div class="evt-row ' + esc(e.kind) + '"><span class="ts">' + esc(e.t) + '</span>'
      + '<span>' + esc(e.msg + (extra ? ' · ' + extra : '')) + '</span></div>';
  }).join('') : '<div class="evt-row dim">暂无事件</div>';
}

async function toggleWorkshop() {
  const on = $('tgWatch').getAttribute('aria-checked') !== 'true';
  let d;
  try {
    d = await api('/api/workshop-watch', { enabled: on });
  } catch (e) {
    return;
  }
  state.watch = d || {};
  renderWorkshop();
}

/* ───────────────────────── 页面切换 ───────────────────────── */

function switchPage(page) {
  state.page = page;
  ['home', 'lib', 'dl'].forEach((p) => { $('page-' + p).hidden = p !== page; });
  const act = $('nav').querySelector('.seg-btn[data-page="' + page + '"]');
  if (act) {
    $('nav').querySelectorAll('.seg-btn').forEach((x) => x.classList.toggle('is-active', x === act));
  }
  $('main').scrollTop = 0;
  if (page === 'lib') loadList();
  if (page === 'dl') {
    loadTrainers();
    refreshWorkshop();
  }
  syncAllSegs();
}

/* ───────────────────────── 启动 ───────────────────────── */

function init() {
  $('logo').innerHTML = icon('lock', 18);
  $('btnRefresh').innerHTML = icon('refresh', 17);
  $('btnReload').innerHTML = icon('refresh', 17);
  $('btnCopy').innerHTML = icon('copy', 15);
  $('btnClear').innerHTML = icon('trash', 15);
  $('keyLink').href = KEY_URL;
  $('bm').textContent = "javascript:(function(){var m=location.pathname.match(/\\/app\\/(\\d+)/);"
    + "if(!m){alert('请在 Steam 游戏页面使用');return}"
    + "window.open('http://127.0.0.1:" + location.port + "/go?appid='+m[1],'_blank')})()";
  hydrateIcons();

  bindSeg($('nav'), (b) => switchPage(b.dataset.page));
  bindSeg($('segFilter'), (b) => { state.filter = b.dataset.filter; renderList(); });
  bindSeg($('segSort'), (b) => { state.sort = b.dataset.sort; renderList(); });

  $('btnRefresh').onclick = () => {
    refreshHealth();
    if (state.page === 'lib') loadList();
    if (state.page === 'dl') { loadTrainers(); refreshWorkshop(); }
  };
  $('btnReload').onclick = () => loadList();
  $('btnGo').onclick = go;
  $('appInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
  $('btnKernel').onclick = installKernel;
  $('btnKey').onclick = saveKey;
  $('keyInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') saveKey(); });
  $('btnDir').onclick = saveDir;
  $('tgCfg').onclick = () => toggleSwitch($('tgCfg'));
  $('tgKill').onclick = () => toggleSwitch($('tgKill'));
  $('btnClient').onclick = restoreClient;
  $('btnRollback').onclick = rollbackClient;
  $('searchInput').addEventListener('input', (e) => { state.search = e.target.value; renderList(); });

  $('btnTrSearch').onclick = trainerSearch;
  $('trInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') trainerSearch(); });
  $('trResults').addEventListener('click', (e) => {
    const b = e.target.closest('[data-act="detail"]');
    if (!b) return;
    trainerDetail(Number(b.closest('.trow').dataset.i));
  });
  $('trFiles').addEventListener('click', (e) => {
    const b = e.target.closest('[data-act="get"]');
    if (!b) return;
    trainerGet(Number(b.dataset.pick));
  });
  $('trDone').addEventListener('click', (e) => {
    const b = e.target.closest('[data-act]');
    if (!b) return;
    const name = b.closest('.trow').dataset.name;
    if (b.dataset.act === 'open') openTrainer(name);
    else removeTrainer(name);
  });
  $('tgWatch').onclick = toggleWorkshop;

  $('btnAuto').onclick = () => {
    state.logAuto = !state.logAuto;
    $('btnAuto').classList.toggle('is-on', state.logAuto);
    if (state.logAuto) $('logScroll').scrollTop = $('logScroll').scrollHeight;
  };
  $('btnCopy').onclick = copyLog;
  $('btnClear').onclick = clearLog;
  $('btnExpand').onclick = () => setDock(!state.logOpen);

  $('modalOk').onclick = () => closeModal(true);
  $('modalCancel').onclick = () => closeModal(false);
  $('modal').addEventListener('click', (e) => { if (e.target === $('modal')) closeModal(false); });
  document.addEventListener('keydown', (e) => {
    if (!modalResolve) return;
    if (e.key === 'Escape') closeModal(false);
    if (e.key === 'Enter') closeModal(true);
  });

  $('libList').addEventListener('click', (e) => {
    const b = e.target.closest('[data-act]');
    if (!b) return;
    const appid = b.closest('.row').dataset.appid;
    if (b.dataset.act === 'update') updateGame(appid);
    else if (b.dataset.act === 'trainer') {
      openTrainerFor(state.rows.find((r) => String(r.appid) === String(appid)));
    } else removeGame(appid);
  });

  window.addEventListener('resize', syncAllSegs);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(syncAllSegs);
  window.addEventListener('focus', refreshHealth);

  setDock(false);
  refreshHealth();

  if (location.pathname === '/go') {
    const appid = new URLSearchParams(location.search).get('appid');
    if (appid) {
      $('appInput').value = appid;
      go();
    }
  } else {
    const qs = new URLSearchParams(location.search);
    const page = qs.get('page');
    if (page === 'lib' || page === 'dl') switchPage(page);
    const q = qs.get('q');
    if (page === 'dl' && q) {
      $('trInput').value = q;
      trainerSearch();
    }
  }
}

init();
