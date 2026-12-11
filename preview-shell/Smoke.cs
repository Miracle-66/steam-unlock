using System;
using System.IO;
using System.Drawing;
using System.Windows.Forms;
using System.Threading.Tasks;
using Microsoft.Web.WebView2.Core;

internal sealed partial class PreviewWindow
{
    private async void NavigationCompleted(object sender, CoreWebView2NavigationCompletedEventArgs args)
    {
        if (!args.IsSuccess) { Fail(new InvalidOperationException("页面加载失败：" + args.WebErrorStatus)); return; }
        pageLoaded = true;
        SyncWindowChrome();
        if (report == null || smokeStarted) return;
        smokeStarted = true;
        try
        {
            Rect window, client;
            if (!GetWindowRect(Handle, out window) || !GetClientRect(Handle, out client)) throw new InvalidOperationException("Cannot read native bounds");
            var monitor = ReadMonitor(MonitorFromWindow(Handle, 2));
            var work = monitor.Work.Value;
            var initial = window.Value;
            if (FormBorderStyle != FormBorderStyle.None || initial.Size != client.Value.Size || !work.Contains(initial))
                throw new InvalidOperationException("The frame or startup window exceeds the working area: " + initial + " / " + work);
            if (!AreDpiAwarenessContextsEqual(GetWindowDpiAwarenessContext(Handle), new IntPtr(-4)))
                throw new InvalidOperationException("The window is not Per-Monitor V2 DPI-aware.");
            var dpi = WindowDpi();
            await Check("native DPI matches WebView CSS output at 100% zoom", "Math.abs(window.devicePixelRatio - " + (dpi/96.0).ToString(System.Globalization.CultureInfo.InvariantCulture) + ") < .025");
            await Check("one integrated row with exact drag regions", "document.querySelectorAll('.shell-window-controls').length===1 && document.querySelector('.shell-window-controls').parentElement.classList.contains('u-top') && getComputedStyle(document.querySelector('.u-top')).getPropertyValue('app-region')==='drag' && getComputedStyle(document.querySelector('#uQuick')).getPropertyValue('app-region')==='no-drag'");
            await RunJs("document.querySelector('[data-window-action=toggle-maximize]').click()");
            await Check("custom maximize", "document.querySelector('[data-window-action=toggle-maximize]').getAttribute('aria-label')==='还原窗口'");
            if (WindowState != FormWindowState.Maximized || !GetWindowRect(Handle, out window) || !work.Contains(window.Value) || window.Value.Size != work.Size)
                throw new InvalidOperationException("Maximize does not exactly fit the screen working area: " + window.Value + " / " + work);
            await RunJs("document.querySelector('[data-window-action=toggle-maximize]').click()");
            await Check("custom restore", "document.querySelector('[data-window-action=toggle-maximize]').getAttribute('aria-label')==='最大化'");
            if (WindowState != FormWindowState.Normal || !GetWindowRect(Handle, out window) || window.Value != initial)
                throw new InvalidOperationException("Restore did not keep the full initial window: " + window.Value + " vs " + initial + " / " + WindowState);
            foreach (uint scale in new uint[]{96,120,144,192})
                foreach (var area in new Rectangle[]{new Rectangle(0,0,1280,760),new Rectangle(-1920,-40,1920,1040),new Rectangle(0,80,1024,660)})
                    if (!area.Contains(StartupBounds(area,scale))) throw new InvalidOperationException("A startup geometry case exceeded its work area.");
            using (var screenshot = File.Create(Path.ChangeExtension(report, ".png")))
                await web.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, screenshot);
            await Check("library", "document.querySelectorAll('.u-game').length===24 && document.querySelector('#uNavCount').textContent==='240'");
            await RunJs("document.querySelector('#uQuick').click()");
            await Check("add dialog", "document.querySelector('#dialog').open && document.activeElement.id==='searchGame'");
            await RunJs("document.querySelector('#searchGame').value='105600';document.querySelector('#globalSearch').requestSubmit()");
            await Check("candidate", "document.querySelector('[data-action=pick-candidate]')!==null && document.querySelector('[data-action=add-selected]').disabled");
            await RunJs("document.querySelector('[data-action=pick-candidate]').click();document.querySelector('[data-action=setup-for-add]').click();document.querySelector('#uEnvironment [data-action=kernel]').click();document.querySelector('#uEnvironment [data-action=key]').click();document.querySelector('[data-action=validate-key]').click()");
            await Check("simulation setup", "model.key==='valid' && !model.busy && model.kernel");
            await RunJs("document.querySelector('#closeDialog').click();document.querySelector('[data-action=resume-add]').click();document.querySelector('[data-action=add-selected]').click()");
            await Check("simulated game added", "!model.busy && document.querySelector('#uNavCount').textContent==='241' && document.querySelector('#gameTitle')?.textContent==='泰拉瑞亚'");
            await RunJs("document.querySelector('#closeDialog').click();document.querySelector('[data-game=\"620\"]').click();document.querySelector('[data-action=manage-workshop]').click()");
            await Check("layered workshop", "document.querySelector('#dialog').open && document.querySelector('#uManager').open && document.querySelectorAll('[data-workshop-id]').length===3");
            await RunJs("document.querySelector('#uManagerClose').click()");
            await Check("close top layer only", "document.querySelector('#dialog').open && !document.querySelector('#uManager').open");
            await RunJs("document.querySelector('#closeDialog').click();document.querySelector('[data-action=page-settings]').click();document.querySelector('[data-action=client-cleanup]').click()");
            await Check("keep Lua", "document.querySelector('#uKeepLua').checked");
            await RunJs("document.querySelector('[data-action=confirm-client-change]').click()");
            await Check("simulated cleanup", "document.querySelector('#dialogBody').textContent.includes('净化完成') && document.querySelector('#uNavCount').textContent==='241'");
            await Check("offline policy", "document.querySelector('meta[http-equiv=Content-Security-Policy]').content.includes(\"connect-src 'none'\") && location.hostname==='steam-unlock-preview.invalid'");
            File.WriteAllText(report, "PASS WebView2: PMv2 DPI " + dpi + "; startup " + initial + " inside work area " + work + "; title-free chrome, maximize/restore, offline workflow.");
            result = 0;
            Close();
        }
        catch (Exception error) { Fail(error); }
    }

    private Task<string> RunJs(string js) { return web.CoreWebView2.ExecuteScriptAsync(js); }
    private async Task Check(string label, string js)
    {
        for (int i = 0; i < 60; i++)
        {
            if (await RunJs(js) == "true") return;
            await Task.Delay(60);
        }
        throw new InvalidOperationException("Preview smoke test failed: " + label);
    }
}
