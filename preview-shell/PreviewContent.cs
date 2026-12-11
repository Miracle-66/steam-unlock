using System;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

internal sealed partial class PreviewWindow
{
    private async void Initialize(object sender, EventArgs args)
    {
        try
        {
            using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream("preview.html"))
            using (var memory = new MemoryStream()) { input.CopyTo(memory); page = memory.ToArray(); }
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string profile = report == null ? Path.Combine(local, "SteamUnlockOfflinePreview", "WebView2")
                : Path.Combine(Path.GetTempPath(), "SteamUnlockPreviewCheck-" + Guid.NewGuid().ToString("N"));
            var env = await CoreWebView2Environment.CreateAsync(null, profile);
            await web.EnsureCoreWebView2Async(env);
            var core = web.CoreWebView2;
            FitCurrentWorkArea();
            core.Settings.AreHostObjectsAllowed = false;
            // The only bridge accepts three literal window commands from the embedded page.
            core.Settings.IsWebMessageEnabled = true;
            core.WebMessageReceived += OnWindowCommand;
            core.Settings.IsNonClientRegionSupportEnabled = true;
            core.Settings.IsZoomControlEnabled = false;
            web.ZoomFactor = 1.0;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.PermissionRequested += (s, request) => request.State = CoreWebView2PermissionState.Deny;
            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All, CoreWebView2WebResourceRequestSourceKinds.All);
            core.WebResourceRequested += (s, request) =>
            {
                if (request.Request.Method == "GET" && request.Request.Uri == Home)
                    request.Response = env.CreateWebResourceResponse(new MemoryStream(page, false), 200, "OK", "Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store");
                else if (request.Request.Uri.StartsWith("http:", StringComparison.OrdinalIgnoreCase) || request.Request.Uri.StartsWith("https:", StringComparison.OrdinalIgnoreCase))
                    request.Response = env.CreateWebResourceResponse(null, 404, "Not available in preview", "Cache-Control: no-store");
            };
            core.NavigationStarting += (s, request) => { if (request.Uri != Home) request.Cancel = true; };
            core.NewWindowRequested += (s, request) => { request.Handled = true; };
            core.NavigationCompleted += NavigationCompleted;
            core.Navigate(Home);
        }
        catch (Exception error) { Fail(error); }
    }

    private void Fail(Exception error)
    {
        result = 1;
        if (report != null) File.WriteAllText(report, "FAIL " + error);
        else MessageBox.Show(this, "无法打开离线体验版。请确认已安装 Microsoft Edge WebView2 Runtime。\n\n" + error.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
        Close();
    }
}
