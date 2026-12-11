'use strict';
/* Steam Unlock 前端逻辑：只做取数、渲染和交互，业务全部在后端 agent.py。 */

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const KEY_URL = 'https://manifesthub2.filegear-sg.me';
const PREFS_KEY = 'steam-unlock.preferences.v1';
const RECENT_KEY = 'steam-unlock.recent.v1';
const systemTheme = window.matchMedia('(prefers-color-scheme: dark)');

function readLocal(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) || fallback; } catch { return fallback; }
}
function writeLocal(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* 文件预览和受限浏览器仍可使用。 */ }
}
const prefs = readLocal(PREFS_KEY, {});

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
  gameResults: [],
  selectedGame: null,
  searchVersion: 0,
  retryTarget: null,
  recent: [],
  view: prefs.view === 'list' ? 'list' : 'grid',
  theme: ['system', 'light', 'dark'].includes(prefs.theme) ? prefs.theme : 'system',
  motion: !!prefs.motion,
  navManual: typeof prefs.nav === 'boolean' ? prefs.nav : null,
  submitting: false,
  activeGame: null,
  jobStarted: 0,
  listVersion: 0,
  listError: false,
  detailAppid: null,
};

function savePrefs() { writeLocal(PREFS_KEY, {view: state.view, theme: state.theme, motion: state.motion, nav: state.navManual}); }
function applyNav() {
  const w = window.innerWidth;
  const collapsed = w >= 761 && (state.navManual === null ? w < 900 : state.navManual);
  $('app').classList.toggle('is-nav-collapsed', collapsed);
  const btn = $('btnNavToggle');
  btn.setAttribute('aria-expanded', String(!collapsed));
  btn.setAttribute('aria-label', collapsed ? '展开侧边栏' : '收起侧边栏');
  btn.title = collapsed ? '展开侧边栏' : '收起侧边栏';
  btn.innerHTML = icon(collapsed ? 'chevronRight' : 'chevronLeft', 18);
}
function applyTheme() {
  const dark = state.theme === 'dark' || (state.theme === 'system' && systemTheme.matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  document.documentElement.dataset.motion = state.motion ? 'reduce' : 'normal';
  $('btnTheme').innerHTML = icon(dark ? 'sun' : 'moon', 18);
  $('btnTheme').setAttribute('aria-label', dark ? '切换为浅色主题' : '切换为深色主题');
  $('segTheme').querySelectorAll('[data-theme]').forEach((b) => b.classList.toggle('is-active', b.dataset.theme === state.theme));
  $('tgMotion').setAttribute('aria-checked', String(state.motion));
  syncSeg($('segTheme'));
}
function changeTheme(theme) { state.theme = theme; savePrefs(); applyTheme(); }
function focusSearch() {
  switchPage('home');
  $('appInput').focus({preventScroll: true});
  $('cardAdd').scrollIntoView({behavior: state.motion ? 'auto' : 'smooth', block: 'start'});
}
function setJourney(step) {
  $('journey').querySelectorAll('li').forEach((li, i) => {
    li.classList.toggle('is-current', i === step);
    li.classList.toggle('is-done', i < step);
    if (i === step) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current');
  });
}

/* ───────────────────────── 网络 ───────────────────────── */

async function api(path, body) {
  if (window.SU_PREVIEW) return window.suPreview.request(path, body);
  const opt = { method: body === undefined ? 'GET' : 'POST', headers: {} };
  if (body !== undefined) {
    opt.headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(body);
  }
  const controller = new AbortController();
  opt.signal = controller.signal;
  const timer = setTimeout(() => controller.abort(), 30000);
  try {
    const r = await fetch(path, opt);
    const data = await r.json().catch(() => ({ error: 'HTTP ' + r.status }));
    if (!r.ok) throw new Error(data.error || 'HTTP ' + r.status);
    return data;
  } finally { clearTimeout(timer); }
}

function report(level, message) {
  if (window.SU_PREVIEW) return;
  try {
    fetch('/api/client-log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ level: level, message: String(message) }),
    }).catch(() => {});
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
  if (seg && seg.id === 'nav') return;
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
  seg.addEventListener('keydown', (e) => {
    const keys = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'];
    if (!keys.includes(e.key)) return;
    const buttons = Array.from(seg.querySelectorAll('.seg-btn'));
    const at = buttons.indexOf(document.activeElement);
    if (at < 0) return;
    e.preventDefault();
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? buttons.length - 1 : (at + (['ArrowRight', 'ArrowDown'].includes(e.key) ? 1 : -1) + buttons.length) % buttons.length;
    buttons[next].click(); buttons[next].focus();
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
  if (open) showTool('logs');
  $('logdock').classList.toggle('is-open', state.logOpen);
  $('btnExpand').innerHTML = icon(state.logOpen ? 'chevronDown' : 'chevronUp', 16);
  $('btnExpand').setAttribute('aria-expanded', String(state.logOpen));
}

function log(text, level) {
  if (!text) return;
  const box = $('logScroll');
  const frag = document.createDocumentFragment();
  String(text).split('\n').forEach((ln) => {
    if (!ln.trim()) return;
    const lv = level || lineLevel(ln);
    const row = document.createElement('span');
    row.className = 'log-line ' + lv;
    row.dataset.level = lv;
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
  filterLogs();
  if (state.logAuto) box.scrollTop = box.scrollHeight;
}

function clearLog() {
  $('logScroll').textContent = '';
  state.logLines = 0;
  $('logCount').textContent = '0 行';
  filterLogs();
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
let modalReturn = null;
let drawerReturn = null;

function trapFocus(e, root) {
  if (e.key !== 'Tab') return;
  const items = Array.from(root.querySelectorAll('button:not([disabled]), a[href], input, select, [tabindex="0"]')).filter((el) => !el.hidden && el.getClientRects().length);
  if (!items.length) { e.preventDefault(); return; }
  const first = items[0], last = items[items.length - 1];
  if (e.shiftKey && (document.activeElement === first || !root.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && (document.activeElement === last || !root.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
}

function confirmDialog(o) {
  if (!$('drawer').hidden) closeDrawer();
  if (modalResolve) closeModal(false);
  return new Promise((resolve) => {
    modalReturn = document.activeElement;
    $('modalIco').className = 'modal-ico ' + (o.tone || 'warn');
    $('modalIco').innerHTML = icon(o.tone === 'bad' ? 'trash' : (o.tone === 'info' ? 'info' : 'alert'), 20);
    $('modalTitle').textContent = o.title || '';
    $('modalText').textContent = o.text || '';
    $('modalInfo').textContent = o.info || '';
    $('modalOk').textContent = o.ok || '确定';
    $('modalOk').className = 'btn ' + (o.tone === 'bad' ? 'btn-danger' : 'btn-primary');
    $('modalCancel').textContent = o.cancel || '取消';
    $('modalCancel').hidden = !!o.single;
    $('modal').hidden = false;
    $('modal').classList.add('is-open');
    $('app').inert = true;
    modalResolve = resolve;
    (o.tone === 'bad' ? $('modalCancel') : $('modalOk')).focus();
  });
}

function closeModal(v) {
  $('modal').classList.remove('is-open');
  $('modal').hidden = true;
  $('app').inert = false;
  const r = modalResolve;
  modalResolve = null;
  if (modalReturn && modalReturn.isConnected) modalReturn.focus();
  modalReturn = null;
  if (r) r(v);
}

function showHelp() {
  confirmDialog({title: '欢迎来到你的游戏工作台', text: '搜索游戏 → 确认名称和 App ID → 开始准备 → 回到 Steam 查看。',
    info: '游戏库：点击封面或名称查看详情，切换卡片 / 列表视图。\n需要关注：上次处理未完成或配置异常，可重试。\n设置：管理环境、API Key，以及深浅主题。\n快捷键：Ctrl + K 搜索 · Alt + 1–4 切换页面 · Esc 关闭弹层。'
      + (window.SU_PREVIEW ? '\n\n当前为离线预览，所有游戏和操作都是演示数据。顶部可以切换成功、部分成功和失败。' : ''), ok: '开始体验', tone: 'info', single: true});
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
    $('vClient').textContent = '缺少 payload 客户端清单，暂时无法回退；页面和游戏库仍可查看。';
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
  $('svcText').textContent = window.SU_PREVIEW ? '离线演示' : '服务运行中';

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
  const payloadMissing = (k.files || []).some((f) => f.payload_missing);
  $('btnKernel').disabled = payloadMissing;
  $('btnKernelText').textContent = payloadMissing ? '缺少 payload，暂不可安装' : '安装 / 修复内核';
  $('envSummary').textContent = payloadMissing ? '缺少 payload · 查看设置' : (k.ready ? '环境已就绪' : '环境待配置');
  const key = d.key || {};
  $('keySummary').textContent = key.valid ? 'Key 有效' : (key.has_key ? 'Key 需检查' : '设置 API Key');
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
  if (!v) { toast('请先输入 API Key', true); $('keyInput').focus(); return; }
  if (!/^[a-f\d]{76}$/i.test(v)) { toast('Key 应为 76 位十六进制字符', true); $('keyInput').focus(); return; }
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
  if (state.page === 'home') requestAnimationFrame(() => ($('resultActions').hidden ? el : $('resultActions')).scrollIntoView({behavior: state.motion ? 'auto' : 'smooth', block: 'nearest'}));
}

/* 搜索和选择共用正式接口；预览仅替换 api() 的数据来源。 */
async function searchGames() {
  const query = $('appInput').value.trim();
  if (!query) { $('gameSearchStatus').textContent = '请输入游戏名称、Steam 链接或 App ID。'; return; }
  const version = ++state.searchVersion;
  if (!state.curJob && !state.submitting) {
    $('result').hidden = true; $('resultActions').hidden = true; $('btnRetry').hidden = true;
    setBadge($('bJob'), '搜索中', 'info');
  }
  setJourney(0);
  state.selectedGame = null;
  state.gameResults = [];
  $('selectedGame').hidden = true;
  $('btnConfirmGo').hidden = true;
  $('gameSearchResults').innerHTML = '';
  $('btnGo').disabled = true;
  $('gameSearchResults').setAttribute('aria-busy', 'true');
  $('gameSearchStatus').textContent = '正在查找游戏…';
  try {
    const data = await api('/api/search?q=' + encodeURIComponent(query));
    if (version !== state.searchVersion) return;
    if (data.error) throw new Error(data.error);
    state.gameResults = data.results || [];
    $('gameSearchResults').classList.toggle('has-single', state.gameResults.length === 1);
    $('gameSearchResults').innerHTML = state.gameResults.map((g, index) =>
      '<button class="game-choice" data-game="' + index + '" aria-pressed="false">'
      + (g.cover ? '<img src="' + esc(g.cover) + '" alt="" />' : '<div class="game-art">' + icon('gamepad', 30) + '</div>')
      + '<span class="game-info"><b>' + esc(g.name) + '</b><small>App ID ' + esc(g.appid) + '</small></span></button>').join('');
    $('gameSearchStatus').textContent = state.gameResults.length ? '找到 ' + state.gameResults.length + ' 个结果，请选择游戏。' : '没有找到游戏，试试英文名、商店链接或 App ID。';
    if (state.gameResults.length === 1) selectGame(0);
  } catch (e) {
    if (version === state.searchVersion) $('gameSearchStatus').textContent = '搜索失败：' + e.message;
  } finally {
    if (version === state.searchVersion) {
      $('btnGo').disabled = false;
      $('gameSearchResults').setAttribute('aria-busy', 'false');
      if (!state.curJob && !state.submitting) setBadge($('bJob'), state.selectedGame ? '待确认' : '空闲', '');
    }
  }
}

function selectGame(index) {
  const game = state.gameResults[index];
  if (!game) return;
  state.selectedGame = game;
  setJourney(1);
  $('gameSearchResults').querySelectorAll('[data-game]').forEach((el) => {
    const selected = Number(el.dataset.game) === index;
    el.classList.toggle('is-selected', selected);
    el.setAttribute('aria-pressed', String(selected));
  });
  $('selectedGame').innerHTML = icon('checkCircle', 21) + '<div><b>' + esc(game.name) + '</b><small>已选择 · App ID ' + esc(game.appid) + '</small></div>';
  $('selectedGame').hidden = false;
  $('btnConfirmGo').hidden = false;
  $('btnConfirmGo').disabled = !!state.curJob || state.submitting;
  if (!state.curJob && !state.submitting) setBadge($('bJob'), '待确认', 'info');
}

function recordAction(j) {
  const game = state.activeGame;
  state.recent.unshift({appid: String(j.appid || ''), name: game && String(game.appid) === String(j.appid) ? game.name : 'App ID ' + j.appid, state: j.state, message: j.error || (j.summary || {}).message || '处理结束', time: Date.now() / 1000});
  state.recent = state.recent.slice(0, 6);
  if (!window.SU_PREVIEW) writeLocal(RECENT_KEY, state.recent);
  renderRecent();
}

function renderRecent() {
  if (!state.recent.length) return;
  const labels = {done: ['准备完成', 'ok'], partial: ['部分成功', 'warn'], error: ['失败', 'bad']};
  $('recentActions').innerHTML = state.recent.map((r, i) => '<div class="recent-action"><div><b>' + esc(r.name) + '</b><small>' + esc(agoText(r.time) + ' · ' + r.message) + '</small></div><span class="badge ' + labels[r.state][1] + '">' + labels[r.state][0] + '</span><button class="icon-btn" data-recent="' + i + '" title="再次选择此游戏" aria-label="再次选择 ' + esc(r.name) + '">' + icon('arrowRight', 15) + '</button></div>').join('');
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

async function go(target, source = 'add') {
  const v = typeof target === 'string' ? target : (state.selectedGame || {}).appid;
  if (!v) return;
  if (state.curJob || state.submitting) {
    toast('已有任务在进行，请等它结束', true);
    return;
  }
  state.submitting = true;
  state.activeGame = state.rows.find((g) => String(g.appid) === String(v))
    || (state.selectedGame && String(state.selectedGame.appid) === String(v) ? state.selectedGame : {appid: String(v), name: 'App ID ' + v});
  state.jobStarted = Date.now();
  state.jobFrom = source;
  $('btnConfirmGo').disabled = true;
  $('btnRetry').hidden = true;
  $('resultActions').hidden = true;
  setBadge($('bJob'), '提交中', 'info');
  setJourney(1);
  if (state.rows.length) renderList();
  let r;
  try {
    r = await api('/api/unlock', { target: v });
    if (!r.job) throw new Error(r.error || '服务没有返回任务编号');
  } catch (e) {
    state.submitting = false;
    finishJob({appid: String(v), state: 'error', error: '无法开始：' + e.message});
    return;
  }
  state.curJob = r.job;
  state.submitting = false;
  if (source === 'manage') setRowBusy(v, true);
  renderList();
  setBadge($('bJob'), '进行中', 'info');
  showResult('<b>' + esc(state.activeGame.name) + '</b><br>正在准备，请稍候…', 'info');
  setProgress('addProgress', null);
  log('已提交任务 appid=' + r.appid);
  pollJob(r.job);
}

async function pollJob(jid) {
  const started = Date.now();
  let failures = 0;
  for (;;) {
    await sleep(800);
    let j;
    try {
      j = await api('/api/job?id=' + jid);
    } catch (e) {
      if (++failures >= 3) {
        finishJob({appid: (state.activeGame || {}).appid, state: 'error', error: '服务连接中断；后台任务可能仍在运行，请确认后再重试。'});
        return;
      }
      continue;
    }
    failures = 0;
    if (j.state === 'running') {
      const total = Number(j.total) || 0;
      const done = Number((j.progress || {}).done) || 0;
      if (total) setProgress('addProgress', Math.round(done * 100 / total));
      const elapsed = Math.round((Date.now() - state.jobStarted) / 1000);
      $('resultText').innerHTML = '<b>' + esc((state.activeGame || {}).name || '正在准备') + '</b><br>'
        + (total ? '处理进度 ' + Math.round(done * 100 / total) + '% · ' : '正在下载清单与准备配置 · ') + '已用时 ' + elapsed + ' 秒';
      if (Date.now() - started > 15 * 60 * 1000) {
        finishJob({appid: j.appid, state: 'error', error: '等待任务超时；请检查日志和后台任务状态。'});
        return;
      }
      continue;
    }
    finishJob(j);
    return;
  }
}

function finishJob(j) {
  state.curJob = null;
  state.submitting = false;
  queueFinished(j);
  const fromManage = state.jobFrom === 'manage';
  state.jobFrom = null;
  hideProgress('addProgress');
  $('btnConfirmGo').disabled = false;
  log((j.log || []).join('\n'));
  const s = j.summary || {};
  recordAction(j);
  setJourney(j.state === 'done' ? 2 : 1);
  $('resultActions').hidden = false;
  state.retryTarget = j.state === 'done' ? null : String(j.appid || '');
  $('btnRetry').hidden = !state.retryTarget;
  if (j.state === 'error') {
    const message = j.error || '任务未完成，请查看日志。';
    log('失败：' + message, 'error');
    setBadge($('bJob'), '失败', 'bad');
    showResult('<b>这次准备未完成</b><br>' + esc(message), 'bad');
    if (fromManage) {
      setRowBusy(j.appid, false);
      toast('更新失败，可以重试或查看游戏详情', true);
    }
    loadList();
    return;
  }
  if (fromManage) {
    setRowBusy(j.appid, false);
    log('appid ' + j.appid + ' 更新完成：清单 ' + s.ok + '/' + s.total
      + '，耗时 ' + s.elapsed + 's');
    toast(j.state === 'partial' ? '部分成功，请查看日志后重试' : '更新完成', j.state === 'partial');
    if (j.state === 'partial') log(s.message, 'warn');
  }
  const i = s.inspect || {};
  const partial = j.state === 'partial';
  setBadge($('bJob'), partial ? '部分成功' : '准备完成', partial ? 'warn' : 'ok');
  showResult(
    '<b>' + (partial ? '部分成功' : '准备完成') + '</b> · 清单 ' + esc(s.ok) + '/' + esc(s.total) + ' · 耗时 ' + esc(s.elapsed) + 's<br>'
    + '游戏配置 ' + (i.lua ? '<b>已写入</b>' : '<b>未生成</b>')
    + ' · 清单落盘 ' + esc(i.manifests) + '/' + esc(i.depots)
    + (i.installed ? ' · <b>游戏已安装</b>' : '')
    + '<br><span>' + esc(s.message || (partial ? '部分内容未就绪，请查看日志并重试。' : '等待 Steam 刷新；准备完成不代表游戏已经安装。')) + '</span>', partial ? 'warn' : 'ok');
  if (!fromManage) toast(partial ? '部分成功，请重试未完成内容' : '准备完成', partial);
  loadList();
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
  let j;
  try {
    j = await waitTask(jid, 700, (j) => {
      const total = j.total || 0;
      const done = (j.progress || {}).done || 0;
      const pct = total ? Math.round(done * 100 / total) : null;
      if (pct != null) {
        setProgress('clientProgress', pct);
        $('btnClientText').textContent = '下载中 ' + pct + '%';
      }
    });
  } catch (e) { j = {state: 'error', error: e.message}; }
    state.clientJob = null;
    hideProgress('clientProgress');
    $('btnClientText').textContent = '回退到 2026-05 客户端';
    log((j.log || []).join('\n'), j.state === 'error' ? 'error' : null);
    if (j.state === 'error') log('失败：' + j.error, 'error');
    else toast('客户端已回退到 2026-05');
    refreshHealth();
}

async function waitTask(jid, interval, progress) {
  const started = Date.now();
  let failures = 0;
  for (;;) {
    await sleep(interval);
    let j;
    try { j = await api('/api/job?id=' + encodeURIComponent(jid)); }
    catch (e) { if (++failures >= 3) throw new Error('服务连接中断；后台任务可能仍在运行，请检查后再重试。'); continue; }
    failures = 0;
    if (j.state !== 'running') return j;
    if (Date.now() - started > 15 * 60 * 1000) throw new Error('等待任务超时，请检查日志和后台任务状态。');
    progress(j);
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
  if (state.filter === 'todo') return !!r.attention;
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
    '匹配的清单缓存 ' + (r.manifests || 0) + ' 个'];
  if (r.installed) parts.push('已装 ' + humanSize((r.acf || {}).size));
  const busy = state.curJob && String((state.activeGame || {}).appid) === String(r.appid);
  const disabled = state.curJob || state.submitting ? ' disabled' : '';
  return '<div class="row' + (busy ? ' is-busy' : '') + (workspace.selected.has(String(r.appid)) ? ' is-selected' : '') + '" data-appid="' + esc(r.appid) + '">'
    + '<label class="game-select"><input type="checkbox" data-select-game="' + esc(r.appid) + '" aria-label="选择 ' + esc(r.name || r.appid) + '"' + (workspace.selected.has(String(r.appid)) ? ' checked' : '') + '></label>'
    + '<button class="cover-button" data-act="detail" aria-label="查看 ' + esc(r.name || r.appid) + ' 的详情">' + cover + '</button>'
    + '<div class="row-main"><div class="row-title"><button class="row-title-button" data-act="detail">' + esc(r.name || '未命名游戏') + '</button></div>'
    + '<div class="row-meta">' + esc(parts.join(' · ')) + '</div><div class="hint">' + esc(r.status_note || '尚未验证') + '</div></div>'
    + '<div class="row-side"><span class="badge ' + (r.installed ? 'ok' : '') + '">'
    + (r.installed ? '已安装' : '未安装') + '</span>'
    + (r.attention ? '<span class="badge warn">需要关注</span>' : '')
    + '<div class="row-actions">'
    + '<button class="btn btn-quiet btn-sm" data-act="repair">' + icon('folder',14) + '修复 / 导入</button>'
    + '<button class="btn btn-quiet btn-sm" data-act="trainer">' + icon('download', 14) + '修改器</button>'
    + '<button class="btn btn-quiet btn-sm" data-act="update"' + disabled + '>' + icon('refresh', 14)
    + (busy ? '准备中…' : r.attention ? '重试' : '更新') + '</button>'
    + '<button class="btn btn-danger btn-sm" data-act="remove"' + disabled + '>' + icon('trash', 14) + '移除</button>'
    + '</div></div></div>';
}

function counts() {
  const rows = state.rows;
  return {
    all: rows.length,
    installed: rows.filter((r) => r.installed).length,
    missing: rows.filter((r) => !r.installed).length,
    todo: rows.filter((r) => r.attention).length,
  };
}

function renderList() {
  const c = counts();
  const labels = { all: '全部', installed: '已安装', missing: '未安装', todo: '需要关注' };
  $('segFilter').querySelectorAll('.seg-btn').forEach((b) => {
    b.textContent = labels[b.dataset.filter] + ' ' + c[b.dataset.filter];
  });
  $('navLibraryCount').textContent = c.all;
  $('libSummary').textContent = c.all ? c.all + ' 个游戏 · ' + c.installed + ' 已安装' : '—';
  $('libBar').toggleAttribute('disabled', !c.all);

  const shown = sortRows(state.rows.filter((r) => matchRow(r) && searchRow(r)));
  $('libList').classList.toggle('is-grid', state.view === 'grid');
  $('libList').innerHTML = shown.map(rowHtml).join('');
  const empty = $('libEmpty');
  empty.hidden = shown.length > 0;
  if (!shown.length) {
    $('libEmptyText').textContent = state.listError ? '暂时无法读取游戏库，请检查服务连接后重试。' : !c.all
      ? '还没有添加游戏。到「添加游戏」搜索名称或贴入链接。'
      : (state.search.trim() ? '没有匹配「' + state.search.trim() + '」的游戏。' : '这个筛选下没有游戏。');
  }
  $('btnLibraryEmpty').textContent = state.listError ? '重试读取' : !c.all ? '添加第一款游戏' : '清除筛选';
  if (state.detailAppid && !$('drawer').hidden) renderDetail();
  syncAllSegs();
  syncSelection();
}

function showSkeleton() {
  $('libList').innerHTML = '<div class="skeleton">'
    + '<div class="sk"></div><div class="sk"></div><div class="sk"></div></div>';
  $('libEmpty').hidden = true;
  $('libSummary').textContent = '读取中…';
}

async function loadList() {
  const version = ++state.listVersion;
  if (state.page === 'lib' && !state.rows.length) showSkeleton();
  else $('libSummary').textContent = '刷新中…';
  try {
    const rows = await api('/api/list');
    if (version !== state.listVersion) return;
    if (!Array.isArray(rows)) throw new Error((rows || {}).error || '游戏库数据格式异常');
    state.rows = rows;
    state.listError = false;
    state.metaDone.clear();
    renderList();
    fetchMetaLoop(0, version);
  } catch (e) {
    if (version !== state.listVersion) return;
    state.listError = true;
    renderList();
    $('libSummary').textContent = '读取失败 · 请刷新重试';
    log('读取已入库列表失败：' + e, 'error');
  }
}

async function fetchMetaLoop(round, version) {
  if (round > 8 || version !== state.listVersion) return;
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
  if (!meta || version !== state.listVersion) return;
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
  fetchMetaLoop(round + 1, version);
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
  await go(String(appid), 'manage');
}

async function removeGame(appid) {
  if (state.curJob || state.submitting) {
    log('已有任务在进行，请等它结束。', 'error');
    return;
  }
  const ok = await confirmDialog({
    title: '移除游戏',
    text: '确定移除「' + ((state.rows.find((r) => String(r.appid) === String(appid)) || {}).name || 'App ID ' + appid) + '」吗？',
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

function openDetail(appid, trigger = document.activeElement) {
  const row = state.rows.find((r) => String(r.appid) === String(appid));
  if (!row) return;
  drawerReturn = trigger;
  state.detailAppid = String(appid);
  renderDetail();
  $('drawer').hidden = false;
  $('app').inert = true;
  $('btnCloseDrawer').focus();
}

function closeDrawer() {
  const appid = state.detailAppid;
  $('drawer').hidden = true;
  $('app').inert = false;
  state.detailAppid = null;
  if (drawerReturn && drawerReturn.isConnected) drawerReturn.focus();
  else {
    const current = $('libList').querySelector('[data-appid="' + CSS.escape(String(appid)) + '"] [data-act="detail"]');
    (current || $('tab-lib')).focus();
  }
  drawerReturn = null;
}

/* ───────────────────────── 游戏卡右键菜单 ───────────────────────── */

const CTX_ITEMS = [
  { id: 'detail', label: '查看详情', ico: 'list' },
  { id: 'update', label: '获取清单', ico: 'download' },
  { id: 'open', label: '打开所在文件夹', ico: 'folder' },
  { id: 'lua', label: '编辑 Lua', ico: 'terminal' },
  { id: 'remove', label: '移除', ico: 'trash', danger: true },
];

let ctxAppid = '';

function openContextMenu(e, appid) {
  ctxAppid = String(appid);
  const menu = $('ctxMenu');
  menu.innerHTML = CTX_ITEMS.map((it) =>
    '<button class="ctx-item' + (it.danger ? ' is-danger' : '') + '" role="menuitem" data-ctx="' + it.id + '">'
    + icon(it.ico, 15) + '<span>' + it.label + '</span></button>').join('');
  menu.hidden = false;
  menu.style.left = Math.max(8, Math.min(e.clientX, window.innerWidth - menu.offsetWidth - 8)) + 'px';
  menu.style.top = Math.max(8, Math.min(e.clientY, window.innerHeight - menu.offsetHeight - 8)) + 'px';
  const first = menu.querySelector('.ctx-item');
  if (first) first.focus();
}

function closeContextMenu() {
  const menu = $('ctxMenu');
  if (!menu || menu.hidden) return;
  menu.hidden = true;
  ctxAppid = '';
}

async function ctxAction(id, appid) {
  if (id === 'detail') {
    const trigger = $('libList').querySelector('[data-appid="' + CSS.escape(appid) + '"] [data-act="detail"]');
    openDetail(appid, trigger || document.activeElement);
  } else if (id === 'update') await updateGame(appid);
  else if (id === 'open') await openLuaFolder(appid);
  else if (id === 'lua') await openLuaEditor(appid);
  else await removeGame(appid);
}

async function openLuaFolder(appid) {
  try {
    const r = await api('/api/lua-open', { appid: appid });
    if (r.ok) toast('已打开 ' + r.msg);
    else toast(r.msg || '打开失败', true);
  } catch (e) {
    toast(e.message || '打开失败', true);
  }
}

/* ───────────────────────── Lua 编辑器 ───────────────────────── */

let luaState = null;
let luaReturn = null;

async function openLuaEditor(appid) {
  let d;
  try {
    d = await api('/api/lua-read?appid=' + encodeURIComponent(appid));
  } catch (e) {
    toast(e.message || '读取 Lua 失败', true);
    return;
  }
  const row = state.rows.find((r) => String(r.appid) === String(appid));
  luaState = { appid: String(appid), path: d.path, copies: (d.files || []).length };
  luaReturn = document.activeElement;
  $('luaTitle').textContent = '编辑 Lua · ' + ((row && row.name) || 'App ID ' + appid);
  $('luaPath').textContent = d.path + (luaState.copies > 1 ? '（另有 ' + (luaState.copies - 1) + ' 个副本，保存时一起更新）' : '');
  $('luaText').value = d.text || '';
  $('luaHint').textContent = '';
  $('luaHint').classList.remove('is-bad');
  $('luaModeHint').textContent = '';
  renderLuaGutter();
  $('luaEditor').hidden = false;
  $('app').inert = true;
  $('luaText').scrollTop = 0;
  $('luaText').focus();
}

function closeLuaEditor() {
  if ($('luaEditor').hidden) return;
  $('luaEditor').hidden = true;
  $('app').inert = false;
  luaState = null;
  if (luaReturn && luaReturn.isConnected) luaReturn.focus();
  luaReturn = null;
}

function renderLuaGutter() {
  const lines = $('luaText').value.split('\n').length;
  const gutter = $('luaGutter');
  if (gutter.childElementCount === lines) return;
  let html = '';
  for (let i = 1; i <= lines; i++) html += '<span>' + i + '</span>';
  gutter.innerHTML = html;
}

function toggleLuaMode() {
  const active = /^[ \t]*setManifestid\(/;
  const commented = /^[ \t]*--[ \t]*setManifestid\(/;
  const lines = $('luaText').value.split('\n');
  const turnOff = lines.some((l) => active.test(l));
  if (!turnOff && !lines.some((l) => commented.test(l))) {
    toast('这个配置里没有 setManifestid 行', true);
    return;
  }
  $('luaText').value = lines.map((l) => {
    if (turnOff) return active.test(l) ? l.replace(/^([ \t]*)/, '$1--') : l;
    return commented.test(l) ? l.replace(/^([ \t]*)--[ \t]?/, '$1') : l;
  }).join('\n');
  renderLuaGutter();
  $('luaModeHint').textContent = turnOff ? '已注释全部 setManifestid：Steam 自动挑版本' : '已启用全部 setManifestid：固定到指定版本';
}

async function saveLua() {
  if (!luaState) return;
  const btn = $('btnLuaSave');
  btn.disabled = true;
  try {
    const r = await api('/api/lua-write', { appid: luaState.appid, text: $('luaText').value });
    const appid = luaState.appid;
    closeLuaEditor();
    if (!r.changed) { toast(r.message || '内容没有变化'); return; }
    log('已保存 appid ' + appid + ' 的 Lua 配置');
    const restart = await confirmDialog({
      title: '已保存，重启 Steam 后生效',
      text: r.message,
      info: '备份：\n' + (r.files || []).map((f) => f.backup).join('\n'),
      ok: '立即重启 Steam',
      cancel: '稍后',
      tone: 'info',
    });
    if (restart) await restartSteam();
    loadList();
  } catch (e) {
    $('luaHint').textContent = e.message || '保存失败';
    $('luaHint').classList.add('is-bad');
  } finally {
    btn.disabled = false;
  }
}

async function restartSteam() {
  try {
    const r = await api('/api/steam-restart', {});
    const steps = r.steps || [];
    log(steps.join('\n'), r.ok ? null : 'error');
    toast(r.ok ? (steps[steps.length - 1] || '已重启 Steam') : '重启失败，请查看日志', !r.ok);
  } catch (e) {
    toast(e.message || '重启失败', true);
  }
}

function renderDetail() {
  const r = state.rows.find((g) => String(g.appid) === state.detailAppid);
  if (!r) { closeDrawer(); return; }
  const next = r.attention ? '重试准备，完成后回到 Steam 查看。' : r.installed ? '游戏已安装。需要重新准备配置时，可以点击「更新配置」。' : '配置准备后，等待 Steam 刷新，再从 Steam 安装游戏。';
  const blocked = state.curJob || state.submitting ? ' disabled' : '';
  $('detailBody').innerHTML = (r.cover ? '<img class="detail-cover" src="' + esc(r.cover) + '" alt="">' : '<div class="detail-cover detail-art">' + icon('gamepad', 52) + '</div>')
    + '<h2 id="detailTitle">' + esc(r.name || 'App ID ' + r.appid) + '</h2><div class="detail-badges"><span class="badge ' + (r.installed ? 'ok' : '') + '">' + (r.installed ? 'Steam 已安装' : 'Steam 未安装') + '</span>' + (r.attention ? '<span class="badge warn">需要关注</span>' : '') + '</div>'
    + '<div class="detail-status' + (r.attention ? ' warn' : '') + '"><b>下一步</b><p>' + esc(next) + '</p><p>' + esc(r.status_note || '') + '</p></div>'
    + '<dl class="kv detail-kv">' + [['App ID', r.appid], ['游戏配置', r.lua ? '已写入' : '未生成'], ['Depot 密钥', (r.depots || 0) + ' 个'], ['匹配清单缓存', (r.manifests || 0) + ' 个'], ['安装体积', r.installed ? humanSize((r.acf || {}).size) : '尚未安装'], ['最近更新', agoText(r.mtime)]].map(([k, v]) => '<div class="kv-row"><dt>' + k + '</dt><dd>' + esc(v) + '</dd></div>').join('') + '</dl>'
    + '<p class="hint" style="margin-top:12px">缓存可能被 Steam 自动清理。缓存数量与 Steam 安装状态分别记录。</p><div class="detail-links"><button class="btn btn-quiet btn-sm" data-detail="copy">' + icon('copy',14) + '复制 App ID</button><a class="btn btn-quiet btn-sm" href="https://store.steampowered.com/app/' + encodeURIComponent(r.appid) + '/" target="_blank" rel="noreferrer">' + icon('external',14) + '商店页面</a></div>';
  $('detailActions').innerHTML = '<button class="btn btn-primary" data-detail="update"' + blocked + '>' + icon('refresh',16) + (r.attention ? '重试准备' : '更新配置') + '</button><button class="btn btn-ghost" data-detail="trainer">修改器</button><button class="btn btn-danger" data-detail="remove"' + blocked + '>移除</button>';
}

function copyText(text, message) {
  const done = () => toast(message);
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
  else fallbackCopy(text, done);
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
  let j;
  try {
    j = await waitTask(jid, 600, (j) => {
      const total = j.total || 0;
      const done = (j.progress || {}).done || 0;
      if (total) {
        const pct = Math.round(done * 100 / total);
        setProgress('trProgress', pct);
        setBadge($('bTrainer'), '下载中 ' + pct + '%', 'info');
      }
    });
  } catch (e) { j = {state: 'error', error: e.message}; }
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
  else if (r.msg) toast(r.msg);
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
  if (!['home', 'lib', 'dl', 'settings'].includes(page)) return;
  state.page = page;
  $('pageTitle').textContent = {home: '添加游戏', lib: '游戏库', dl: '工具', settings: '设置'}[page];
  ['home', 'lib', 'dl', 'settings'].forEach((p) => { $('page-' + p).hidden = p !== page; });
  const act = $('nav').querySelector('.seg-btn[data-page="' + page + '"]');
  if (act) {
    $('nav').querySelectorAll('.seg-btn').forEach((x) => { x.classList.toggle('is-active', x === act); x.setAttribute('aria-selected', String(x === act)); x.tabIndex = x === act ? 0 : -1; });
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
  hydrateIcons();
  applyTheme();
  applyNav();
  setJourney(0);
  if (!window.SU_PREVIEW) {
    const saved = readLocal(RECENT_KEY, []);
    state.recent = Array.isArray(saved) ? saved.filter((r) => r && /^\d+$/.test(r.appid) && ['done', 'partial', 'error'].includes(r.state)).slice(0, 6) : [];
    renderRecent();
  }
  $('segView').querySelectorAll('[data-view]').forEach((b) => b.classList.toggle('is-active', b.dataset.view === state.view));

  bindSeg($('nav'), (b) => switchPage(b.dataset.page));
  bindSeg($('segFilter'), (b) => { state.filter = b.dataset.filter; renderList(); });
  bindSeg($('segSort'), (b) => { state.sort = b.dataset.sort; renderList(); });
  bindSeg($('segView'), (b) => { state.view = b.dataset.view; savePrefs(); renderList(); });
  bindSeg($('segTheme'), (b) => changeTheme(b.dataset.theme));
  $('btnTheme').onclick = () => changeTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  systemTheme.addEventListener('change', () => { if (state.theme === 'system') applyTheme(); });
  $('tgMotion').onclick = () => { state.motion = !state.motion; savePrefs(); applyTheme(); };
  $('btnNavToggle').onclick = () => {
    state.navManual = !$('app').classList.contains('is-nav-collapsed');
    savePrefs();
    applyNav();
  };
  window.addEventListener('resize', applyNav);
  $('btnQuickSearch').onclick = focusSearch;
  $('btnHelp').onclick = showHelp;
  $('btnHomeLibrary').onclick = $('btnResultLibrary').onclick = () => switchPage('lib');
  $('btnResultLog').onclick = () => setDock(true);
  $('btnLibraryAdd').onclick = focusSearch;
  $('btnLibraryEmpty').onclick = () => {
    if (state.listError) loadList();
    else if (!state.rows.length) focusSearch();
    else { state.filter = 'all'; state.search = ''; $('searchInput').value = ''; $('segFilter').querySelectorAll('[data-filter]').forEach((b) => b.classList.toggle('is-active', b.dataset.filter === 'all')); renderList(); }
  };

  $('btnRefresh').onclick = () => {
    refreshHealth();
    if (state.page === 'lib') loadList();
    if (state.page === 'dl') { loadTrainers(); refreshWorkshop(); }
  };
  $('btnReload').onclick = () => loadList();
  $('btnGo').onclick = searchGames;
  $('appInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') searchGames(); });
  $('appInput').addEventListener('input', () => {
    ++state.searchVersion; state.selectedGame = null; state.gameResults = [];
    $('gameSearchResults').innerHTML = ''; $('gameSearchResults').setAttribute('aria-busy', 'false');
    $('selectedGame').hidden = true; $('btnConfirmGo').hidden = true; $('btnGo').disabled = false;
    $('gameSearchStatus').textContent = $('appInput').value.trim() ? '输入已改变，请重新搜索。' : '搜索后选择一个游戏，确认名称和 App ID。';
    if (!state.curJob && !state.submitting) { setJourney(0); setBadge($('bJob'), '空闲', ''); $('result').hidden = true; $('resultActions').hidden = true; $('btnRetry').hidden = true; }
  });
  $('gameSearchResults').onclick = (e) => { const b = e.target.closest('[data-game]'); if (b) selectGame(Number(b.dataset.game)); };
  document.querySelectorAll('[data-query]').forEach((b) => { b.onclick = () => { $('appInput').value = b.dataset.query; searchGames(); }; });
  $('btnConfirmGo').onclick = () => go();
  $('btnRetry').onclick = () => { switchPage('home'); go(state.retryTarget); };
  $('btnEnv').onclick = $('btnKeySettings').onclick = () => switchPage('settings');
  $('btnTools').onclick = () => switchPage('dl');
  $('btnOpenLibrary').onclick = () => switchPage('lib');
  $('recentActions').onclick = (e) => { const b = e.target.closest('[data-recent]'); if (b) { switchPage('home'); $('appInput').value = state.recent[Number(b.dataset.recent)].appid; searchGames(); } };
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
  $('btnCloseDrawer').onclick = closeDrawer;
  $('drawer').addEventListener('click', (e) => {
    if (e.target === $('drawer')) { closeDrawer(); return; }
    const b = e.target.closest('[data-detail]');
    if (!b) return;
    const appid = state.detailAppid;
    const row = state.rows.find((r) => String(r.appid) === appid);
    if (b.dataset.detail === 'copy') { copyText(appid, 'App ID 已复制'); return; }
    closeDrawer();
    if (b.dataset.detail === 'update') runAction(() => updateGame(appid));
    else if (b.dataset.detail === 'remove') runAction(() => removeGame(appid));
    else if (b.dataset.detail === 'trainer') openTrainerFor(row);
  });
  document.addEventListener('keydown', (e) => {
    if (modalResolve) { if (e.key === 'Escape') { e.preventDefault(); closeModal(false); } else trapFocus(e, $('modal')); return; }
    if (!$('drawer').hidden) { if (e.key === 'Escape') { e.preventDefault(); closeDrawer(); } else trapFocus(e, $('drawer')); return; }
    if (!$('luaEditor').hidden) { if (e.key === 'Escape') { e.preventDefault(); closeLuaEditor(); } else trapFocus(e, $('luaEditor')); return; }
    if (!$('ctxMenu').hidden) { if (e.key === 'Escape') { e.preventDefault(); closeContextMenu(); } return; }
    const typing = e.target instanceof Element && e.target.closest('input,textarea,select,[contenteditable="true"]');
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); focusSearch(); }
    else if (e.altKey && /^[1-4]$/.test(e.key)) { e.preventDefault(); switchPage(['home','lib','dl','settings'][Number(e.key)-1]); }
    else if (!typing && e.key === '/') { e.preventDefault(); focusSearch(); }
  });

  $('libList').addEventListener('click', (e) => {
    const b = e.target.closest('[data-act]');
    if (!b) return;
    const appid = b.closest('.row').dataset.appid;
    if (b.dataset.act === 'detail') openDetail(appid, b);
    else if (b.dataset.act === 'repair') repairGame(appid);
    else if (b.dataset.act === 'update') runAction(() => updateGame(appid));
    else if (b.dataset.act === 'trainer') {
      openTrainerFor(state.rows.find((r) => String(r.appid) === String(appid)));
    } else runAction(() => removeGame(appid));
  });

  $('libList').addEventListener('contextmenu', (e) => {
    const row = e.target.closest('.row');
    if (!row) return;
    e.preventDefault();
    openContextMenu(e, row.dataset.appid);
  });
  $('ctxMenu').addEventListener('click', (e) => {
    const b = e.target.closest('[data-ctx]');
    if (!b) return;
    const appid = ctxAppid;
    closeContextMenu();
    runAction(() => ctxAction(b.dataset.ctx, appid));
  });
  document.addEventListener('click', (e) => { if (!$('ctxMenu').contains(e.target)) closeContextMenu(); });
  window.addEventListener('blur', closeContextMenu);
  $('main').addEventListener('scroll', closeContextMenu, { passive: true });

  $('btnCloseLua').onclick = closeLuaEditor;
  $('btnLuaCancel').onclick = closeLuaEditor;
  $('btnLuaSave').onclick = () => runAction(saveLua);
  $('btnLuaMode').onclick = toggleLuaMode;
  $('luaText').addEventListener('input', renderLuaGutter);
  $('luaText').addEventListener('scroll', () => { $('luaGutter').scrollTop = $('luaText').scrollTop; });
  $('luaEditor').addEventListener('click', (e) => { if (e.target === $('luaEditor')) closeLuaEditor(); });

  document.addEventListener('error', (e) => {
    if (e.target.tagName !== 'IMG') return;
    const img = e.target, fallback = document.createElement('div');
    fallback.className = img.classList.contains('row-cover') ? 'row-cover-ph' : img.classList.contains('detail-cover') ? 'detail-cover detail-art' : 'game-art';
    fallback.innerHTML = icon('gamepad', 30); img.replaceWith(fallback);
  }, true);
  document.addEventListener('su-preview-notice', (e) => toast(e.detail));
  ['btnClient', 'btnRollback', 'btnKey', 'btnKernel', 'btnDir'].forEach((id) => { const action = $(id).onclick; $(id).onclick = () => runAction(action); });

  window.addEventListener('resize', syncAllSegs);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(syncAllSegs);
  window.addEventListener('focus', refreshHealth);

  initWorkspace();
  setDock(false);
  refreshHealth();
  loadList();

  if (location.pathname === '/go') {
    const appid = new URLSearchParams(location.search).get('appid');
    if (appid) {
      $('appInput').value = appid;
      go(appid);
    }
  } else {
    const qs = new URLSearchParams(location.search);
    const page = qs.get('page');
    if (['lib', 'dl', 'settings'].includes(page)) switchPage(page);
    const q = qs.get('q');
    if (page === 'dl' && q) {
      $('trInput').value = q;
      trainerSearch();
    }
  }
}

function runAction(action) {
  Promise.resolve().then(action).catch((e) => { log(e.message || String(e), 'error'); toast(e.message || '操作失败，请查看日志', true); });
}

init();
