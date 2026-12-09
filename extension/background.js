// 扩展侧的唯一职责：把内容脚本的请求转给本地服务。
// 走 background 而不是内容脚本直连，可以绕开商店页面的 CORS / 私有网络限制。

const BASE = "http://127.0.0.1:8737";

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || msg.type !== "su-api") return;
  const init = {
    method: msg.method || "GET",
    headers: { "Content-Type": "application/json" },
  };
  if (msg.body !== undefined) init.body = JSON.stringify(msg.body);

  fetch(BASE + msg.path, init)
    .then(async (r) => {
      let data = null;
      try {
        data = await r.json();
      } catch (_) {
        data = null;
      }
      sendResponse({ ok: r.ok, status: r.status, data });
    })
    .catch((e) => sendResponse({ ok: false, offline: true, error: String(e) }));

  return true; // 异步响应
});
