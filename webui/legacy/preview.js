'use strict';
/* 离线演示适配器：所有请求在内存完成，正式页面不加载此文件。 */
(() => {
  window.SU_PREVIEW = true;
  const art = (title, color) => {
    const motifs = title.includes('STARDEW') ? '<path d="M0 170Q70 100 170 157T460 120V215H0Z" fill="#172f35" opacity=".6"/><path d="M320 138V90l35-23 35 23v48Z" fill="#c9d9b7" opacity=".3"/><path d="m308 91 47-34 47 34" stroke="#f3d59c" stroke-width="4" fill="none"/><circle cx="399" cy="40" r="18" fill="#dfe7ad" opacity=".5"/>'
      : title.includes('HADES') ? '<path d="m342 34-46 61 43 77 51-79Z" fill="none" stroke="#f7ceb8" opacity=".3" stroke-width="2"/><path d="M339 32v139m-51-79h101" stroke="#dca697" opacity=".4"/><circle cx="342" cy="93" r="53" fill="none" stroke="#dca697" opacity=".17"/>'
      : title.includes('HOLLOW') ? '<path d="M321 44q-20 51 10 54l-7 59h40l-7-59q30-3 10-54l-12 32h-22Z" fill="#d7e7f3" opacity=".45"/><ellipse cx="335" cy="95" rx="4" ry="8" fill="#162639"/><ellipse cx="354" cy="95" rx="4" ry="8" fill="#162639"/><path d="m330 155-22 35h76l-22-35" fill="#142633" opacity=".8"/>'
      : '<g fill="none" stroke="#e2c177" opacity=".4" stroke-width="2"><circle cx="344" cy="80" r="41"/><circle cx="321" cy="115" r="41"/><circle cx="367" cy="115" r="41"/><path d="M344 27v146m-24-147 24 16 24-16"/></g>';
    return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="460" height="215"><defs><linearGradient id="g" x2="1" y2="1"><stop stop-color="' + color + '"/><stop offset="1" stop-color="#101c2e"/></linearGradient></defs><rect width="460" height="215" fill="url(#g)"/><circle cx="430" cy="0" r="175" fill="white" opacity=".035"/>' + motifs + '<path d="M27 31h24" stroke="white" opacity=".4" stroke-width="2"/><text x="27" y="149" font-size="' + (title.length > 12 ? '23' : '30') + '" fill="#f5f5ed" font-family="Segoe UI,Arial" letter-spacing="1.2" font-weight="600">' + title + '</text><text x="28" y="175" font-size="8" fill="#c0d4db" font-family="Arial" letter-spacing="2">YOUR NEXT ADVENTURE</text></svg>');
  };
  const catalog = [
    {appid: '413150', name: 'Stardew Valley · 星露谷物语', words: '星露谷 星露谷物语 stardew valley', cover: art('STARDEW VALLEY', '#346a68')},
    {appid: '1145350', name: 'Hades II', words: '哈迪斯 哈迪斯2 hades ii hades 2', cover: art('HADES II', '#765469')},
    {appid: '367520', name: 'Hollow Knight · 空洞骑士', words: '空洞骑士 hollow knight', cover: art('HOLLOW KNIGHT', '#405778')},
    {appid: '1245620', name: 'ELDEN RING · 艾尔登法环', words: '艾尔登 法环 elden ring', cover: art('ELDEN RING', '#706238')},
  ];
  let rows, jobs, trainers, sequence, watchEnabled;
  function reset() {
    sequence = 0; jobs = new Map(); trainers = []; watchEnabled = false;
    rows = catalog.slice(0, 3).map((g, index) => ({...g, lua: true, installed: index !== 1,
      depots: 4, manifests: index === 0 ? 0 : 2, attention: index === 1,
      acf: index !== 1 ? {size: (index + 1) * 1024 ** 3} : null, mtime: Date.now() / 1000 - index * 3600,
      status_note: index === 1 ? '最近处理部分完成，可重试。' : 'Steam 已安装；缓存被清理不影响安装状态。'}));
    window.suPreviewPackages.reset(rows);
  }
  reset();
  const clone = (value) => JSON.parse(JSON.stringify(value));
  async function request(path, body) {
    await new Promise((resolve) => setTimeout(resolve, 160));
    const url = new URL(path, 'https://preview.invalid');
    if (url.pathname.startsWith('/api/package/') || url.pathname.startsWith('/api/community/')) return window.suPreviewPackages.request(url.pathname, body, rows);
    if (url.pathname === '/api/diagnose') return {checks: [{name:'Steam 目录',status:'ok',detail:'D:\\Steam（示例路径）'}, {name:'安装资源',status:'warn',detail:'未提供 payload；配置导入仍可体验',next:'补充 payload 后可安装内核',page:'settings'}, {name:'API Key',status:'warn',detail:'尚未设置；社区获取和配置导入无需 Key',next:'常规清单下载可在设置中保存 Key',page:'settings'}, {name:'Steam 进程',status:'ok',detail:'离线体验不会操作 Steam'}]};
    if (url.pathname === '/api/health') return {
      ok: true, steam_ok: true, steam_dir: 'D:\\Steam（示例路径）', admin: false, steam_running: false,
      kernel: {ready: false, cfg: false, files: ['OpenSteamTool.dll', 'dwmapi.dll', 'xinput1_4.dll'].map((name) => ({name, present: false, payload_missing: true}))},
      key: {has_key: false, valid: null}, client: {target: {packages: []}, backup: ''},
    };
    if (url.pathname === '/api/search') {
      const query = (url.searchParams.get('q') || '').trim().toLowerCase();
      const id = query.match(/\/app\/(\d+)/) || query.match(/^(\d+)$/);
      return {results: clone(catalog.filter((g) => id ? g.appid === id[1] : g.words.includes(query) || g.name.toLowerCase().includes(query)))};
    }
    if (url.pathname === '/api/list') return clone(rows);
    if (url.pathname === '/api/meta') return Object.fromEntries(rows.map((g) => [g.appid, {name: g.name, cover: g.cover}]));
    if (url.pathname === '/api/unlock') {
      const appid = String(body.target || body.appid || '');
      const game = catalog.find((g) => g.appid === appid);
      if (!game) return {error: '演示仅支持页面中的示例游戏。'};
      const id = 'demo-' + (++sequence);
      jobs.set(id, {id, appid, game, outcome: document.getElementById('previewOutcome').value, started: Date.now(), kind: 'unlock'});
      return {job: id, appid};
    }
    if (url.pathname === '/api/job') {
      const job = jobs.get(url.searchParams.get('id'));
      if (!job) throw new Error('演示任务不存在');
      if (Date.now() - job.started < 1200) return {id: job.id, appid: job.appid, state: 'running', progress: {done: 60}, total: 100};
      if (job.kind === 'trainer') return {id: job.id, state: 'done', log: ['演示下载完成；未创建任何文件。'], summary: {}};
      const partial = job.outcome === 'partial', failed = job.outcome === 'error';
      if (!job.applied) {
        const existing = rows.find((g) => g.appid === job.appid);
        if (existing) { existing.attention = partial || failed; existing.mtime = Date.now() / 1000; if (!failed) existing.manifests = partial ? 2 : 4; existing.status_note = failed ? '最近处理失败，请重试。' : partial ? '部分内容未就绪，请重试。' : '准备完成，等待 Steam 刷新。'; }
        else if (!failed) rows.unshift({...job.game, lua: true, installed: false, depots: 4, manifests: partial ? 2 : 4, attention: partial, status_note: partial ? '部分内容未就绪，请重试。' : '准备完成，等待 Steam 刷新。', mtime: Date.now() / 1000});
        job.applied = true;
      }
      return {id: job.id, appid: job.appid, kind: 'unlock', state: job.outcome,
        error: failed ? '模拟网络失败，未完成准备；可以切换为成功后重试。' : null,
        log: [failed ? '演示：网络连接失败。' : partial ? '演示：4 个清单中有 2 个完成，2 个未完成。' : '演示：准备完成，等待 Steam 刷新。'],
        summary: {ok: failed ? 0 : partial ? 2 : 4, total: 4, elapsed: 1.6, inspect: {lua: !failed, manifests: partial ? 2 : 4, depots: 4}, message: partial ? '部分内容未就绪，请查看日志并重试。' : '准备完成，等待 Steam 刷新。'}};
    }
    if (url.pathname === '/api/remove') { rows = rows.filter((g) => g.appid !== String(body.appid)); return {ok: true, steps: ['已从演示游戏库移除；没有操作真实文件。']}; }
    if (url.pathname === '/api/workshop-watch') { if (body) watchEnabled = !!body.enabled; return {enabled: watchEnabled, running: false, fixed: 0, failed: 0, scans: 0, events: []}; }
    if (url.pathname === '/api/trainer-search') return {results: [{title: (url.searchParams.get('q') || '示例游戏') + ' · 演示修改器', url: 'https://flingtrainer.com/trainer/demo/'}]};
    if (url.pathname === '/api/trainer-detail') return {title: '示例修改器', version: '演示版本', downloads: [{name: 'Demo Trainer.zip', kind: 'zip', url: 'https://preview.invalid/demo.zip'}]};
    if (url.pathname === '/api/trainer-get') { const id = 'demo-' + (++sequence); jobs.set(id, {id, kind: 'trainer', started: Date.now()}); trainers.push({name: 'Demo Trainer', path: '演示路径', size: 1024 ** 2, files: 1, mtime: Date.now() / 1000}); return {job: id}; }
    if (url.pathname === '/api/trainer-list') return clone(trainers);
    if (url.pathname === '/api/trainer-remove') { trainers = trainers.filter((t) => t.name !== body.name); return {ok: true, steps: ['已从演示列表移除。']}; }
    if (url.pathname === '/api/trainer-open') return {ok: true, msg: '演示模式不会打开本机目录。'};
    if (url.pathname === '/api/lua-read') {
      const appid = url.searchParams.get('appid') || '0';
      const path = 'D:\\Steam\\config\\lua\\' + appid + '.lua';
      return {appid, path, mode: 'mixed', files: [{path, mtime: Date.now() / 1000}],
        text: 'addappid(' + appid + ')\n\naddappid(1000, 1, "0000000000000000000000000000000000000000000000000000000000000001")\n\n-- Manifests\nsetManifestid(1000, "1234567890123456780")\n'};
    }
    if (url.pathname === '/api/lua-write') {
      const path = 'D:\\Steam\\config\\lua\\' + body.appid + '.lua';
      return {ok: true, changed: true, files: [{path, backup: path + '.bak-20261210-120000'}], message: '演示：已保存 1 个文件；重启 Steam 后生效'};
    }
    if (url.pathname === '/api/lua-open') return {ok: true, msg: '演示模式不会打开本机目录。'};
    if (url.pathname === '/api/steam-restart') return {ok: true, steps: ['演示模式不会重启 Steam。']};
    if (url.pathname === '/api/key' || url.pathname === '/api/steam-dir') return {ok: false, msg: '演示模式不会保存 Key 或修改 Steam 路径。'};
    if (url.pathname === '/api/client-log') return {ok: true};
    return {error: '此操作需要真实环境，离线预览暂不执行。'};
  }
  window.suPreview = {request, demoFile: window.suPreviewPackages.demoFile};
  document.getElementById('app').classList.add('is-preview');
  document.getElementById('previewBanner').hidden = false;
  document.getElementById('btnResetPreview').onclick = () => location.reload();
  document.addEventListener('click', (event) => { const a = event.target.closest('a'); if (a && !(a.hasAttribute('download') && a.href.startsWith('blob:'))) { event.preventDefault(); document.dispatchEvent(new CustomEvent('su-preview-notice', {detail: '离线预览不会打开外部链接'})); } });
})();
