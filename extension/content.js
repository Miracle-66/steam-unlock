// Steam 商店页面浮层：识别 appid -> 调本地服务 -> 显示进度
(() => {
  const hit = location.pathname.match(/\/app\/(\d+)/);
  if (!hit) return;
  if (window.__steamUnlockLoaded) return;
  window.__steamUnlockLoaded = true;

  const appid = hit[1];
  const gameName =
    (document.querySelector(".apphub_AppName") || {}).textContent ||
    document.title.split(" on Steam")[0] ||
    "AppID " + appid;

  const host = document.createElement("div");
  host.id = "steam-unlock-host";
  host.style.cssText =
    "position:fixed;right:20px;bottom:20px;z-index:2147483647;font-family:'Segoe UI',system-ui,'Microsoft YaHei',sans-serif";
  const root = host.attachShadow({ mode: "open" });
  document.documentElement.appendChild(host);

  root.innerHTML = `
<style>
  :host{all:initial}
  *{box-sizing:border-box;margin:0;padding:0;font-family:inherit}
  .pill{display:flex;align-items:center;gap:7px;background:#16202d;border:1px solid #2a3f55;
        color:#c7d5e0;padding:9px 15px;border-radius:22px;cursor:pointer;font-size:13px;
        box-shadow:0 4px 14px rgba(0,0,0,.45);transition:.15s;user-select:none}
  .pill:hover{border-color:#66c0f4;color:#fff}
  .dot{width:7px;height:7px;border-radius:50%;background:#6b7885}
  .dot.on{background:#5ba32b}
  .dot.off{background:#d94126}
  .card{width:308px;background:#16202d;border:1px solid #2a3f55;border-radius:10px;
        box-shadow:0 10px 34px rgba(0,0,0,.55);overflow:hidden;color:#c7d5e0;font-size:13px}
  .hd{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;
      background:#1b2838;border-bottom:1px solid #2a3f55}
  .hd b{color:#fff;font-size:13px;font-weight:600}
  .x{cursor:pointer;color:#8f98a0;font-size:16px;line-height:1;padding:0 2px}
  .x:hover{color:#fff}
  .bd{padding:13px 14px}
  .row{display:flex;justify-content:space-between;gap:10px;padding:4px 0;font-size:12px}
  .row span{color:#8f98a0}
  .row b{font-weight:500;color:#c7d5e0}
  .ok{color:#8ed16f!important}.bad{color:#ff9b8a!important}.warn{color:#e0a426!important}
  button{width:100%;margin-top:11px;background:#66c0f4;color:#16202d;border:0;border-radius:5px;
         padding:9px;font-size:13px;font-weight:600;cursor:pointer}
  button:disabled{background:#2a3f55;color:#6b7885;cursor:not-allowed}
  #log{margin-top:10px;background:#0e1621;border:1px solid #22344a;border-radius:5px;
       padding:8px;max-height:120px;overflow:auto;font-family:Consolas,monospace;
       font-size:11px;line-height:1.5;white-space:pre-wrap;display:none;color:#8f98a0}
  .hint{margin-top:9px;font-size:11px;color:#6b7885;line-height:1.5}
</style>
<div id="box"></div>`;

  const box = root.getElementById("box");
  let expanded = false;
  let busy = false;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function api(path, body) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(
          { type: "su-api", path, method: body ? "POST" : "GET", body },
          (r) => resolve(r || { ok: false, offline: true })
        );
      } catch (e) {
        resolve({ ok: false, offline: true, error: String(e) });
      }
    });
  }

  function renderPill(online) {
    const pill = el("div", "pill");
    pill.appendChild(el("span", "dot " + (online === true ? "on" : online === false ? "off" : "")));
    pill.appendChild(el("span", "", "入库"));
    pill.onclick = () => {
      expanded = true;
      renderCard();
    };
    box.replaceChildren(pill);
  }

  function renderCard() {
    const card = el("div", "card");

    const hd = el("div", "hd");
    hd.appendChild(el("b", "", "Steam Unlock"));
    const x = el("div", "x", "×");
    x.onclick = () => {
      expanded = false;
      renderPill(true);
      refresh();
    };
    hd.appendChild(x);
    card.appendChild(hd);

    const bd = el("div", "bd");
    const rName = el("div", "row");
    rName.appendChild(el("span", "", "游戏"));
    rName.appendChild(el("b", "", gameName.length > 22 ? gameName.slice(0, 22) + "…" : gameName));
    bd.appendChild(rName);

    const rId = el("div", "row");
    rId.appendChild(el("span", "", "AppID"));
    rId.appendChild(el("b", "", appid));
    bd.appendChild(rId);

    const rSrv = el("div", "row");
    rSrv.appendChild(el("span", "", "本地服务"));
    const vSrv = el("b", "", "检测中…");
    rSrv.appendChild(vSrv);
    bd.appendChild(rSrv);

    const rKey = el("div", "row");
    rKey.appendChild(el("span", "", "API Key"));
    const vKey = el("b", "", "—");
    rKey.appendChild(vKey);
    bd.appendChild(rKey);

    const btn = el("button", "", "开始入库");
    bd.appendChild(btn);

    const log = el("div", "", "");
    log.id = "log";
    bd.appendChild(log);

    const hint = el("div", "hint", "完成后需重启 Steam 才会生效。");
    bd.appendChild(hint);

    card.appendChild(bd);
    box.replaceChildren(card);

    function setLog(lines, color) {
      log.style.display = lines && lines.length ? "block" : "none";
      log.textContent = (lines || []).join("\n");
      log.style.color = color || "#8f98a0";
      log.scrollTop = log.scrollHeight;
    }

    async function refresh() {
      const r = await api("/api/health");
      if (!r.ok || !r.data) {
        vSrv.textContent = "未启动";
        vSrv.className = "bad";
        vKey.textContent = "—";
        btn.disabled = true;
        btn.textContent = "请先启动 SteamUnlock.exe";
        return;
      }
      const d = r.data;
      vSrv.textContent = d.steam_ok ? "在线" : "在线（未找到 Steam）";
      vSrv.className = d.steam_ok ? "ok" : "warn";
      const k = d.key || {};
      if (!k.has_key) {
        vKey.textContent = "未设置";
        vKey.className = "bad";
      } else if (k.valid === false) {
        vKey.textContent = "已过期";
        vKey.className = "bad";
      } else if (k.valid === true) {
        vKey.textContent = "有效";
        vKey.className = "ok";
      } else {
        vKey.textContent = "未校验";
        vKey.className = "warn";
      }
      if (!d.kernel.ready) {
        hint.textContent = "内核未安装，请先打开本地面板安装内核。";
        hint.className = "hint warn";
      }
      btn.disabled = !d.kernel.ready;
      btn.textContent = d.kernel.ready ? "开始入库" : "内核未就绪";
    }

    btn.onclick = async () => {
      if (busy) return;
      busy = true;
      btn.disabled = true;
      btn.textContent = "处理中…";
      setLog(["提交任务…"]);
      const r = await api("/api/unlock", { target: appid });
      if (!r.ok || !r.data || r.data.error) {
        const msg = (r.data && r.data.error) || (r.offline ? "本地服务未启动" : "请求失败");
        setLog([msg], "#ff9b8a");
        btn.textContent = "重试";
        btn.disabled = false;
        busy = false;
        return;
      }
      const job = r.data.job;
      const timer = setInterval(async () => {
        const s = await api("/api/job?id=" + job);
        if (!s.ok || !s.data) return;
        const d = s.data;
        setLog(d.log);
        if (d.state === "running") return;
        clearInterval(timer);
        busy = false;
        if (d.state === "error") {
          setLog((d.log || []).concat(["", "失败：" + d.error]), "#ff9b8a");
          btn.textContent = "重试";
          btn.disabled = false;
          return;
        }
        const sum = d.summary || {};
        const ins = sum.inspect || {};
        const lines = [
          "完成：清单 " + sum.ok + "/" + sum.total + "，耗时 " + sum.elapsed + "s",
          "lua " + (ins.lua ? "已写入" : "未生成") + " · 清单落盘 " + ins.manifests + "/" + ins.depots,
        ];
        if (ins.installed) lines.push("游戏已安装，直接启动即可");
        lines.push("", "重启 Steam 后生效。");
        setLog(lines, "#8ed16f");
        btn.textContent = "完成";
        btn.disabled = true;
      }, 900);
    };

    refresh();
  }

  renderPill(null);
  // 静默探测一次服务状态，用于给药丸上的小圆点上色
  api("/api/health").then((r) => {
    if (!expanded) renderPill(!!(r.ok && r.data));
  });
})();
