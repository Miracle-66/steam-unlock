(() => {
  const chrome = window.chrome?.webview;
  if (!chrome) return;
  const controls = document.querySelector('.shell-window-controls');
  const maximize = controls.querySelector('[data-window-action="toggle-maximize"]');
  const glyph = maximize.querySelector('path');
  controls.addEventListener('click', event => {
    const button = event.target.closest('button[data-window-action]');
    if (button) chrome.postMessage('window:' + button.dataset.windowAction);
  });
  window.updateWindowChrome = maximized => {
    const text = maximized ? '还原窗口' : '最大化';
    maximize.title = text;
    maximize.setAttribute('aria-label', text);
    glyph.setAttribute('d', maximized ? 'M3.5 6.5h6v6h-6zM6.5 6.5v-3h6v6h-3' : 'M3.5 3.5h9v9h-9z');
  };
})();
