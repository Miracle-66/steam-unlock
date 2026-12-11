using System;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("Steam Unlock Offline Preview")]
[assembly: AssemblyDescription("Offline interface preview. No Steam access and no backend.")]
[assembly: AssemblyVersion("0.5.1.0")]

internal sealed partial class PreviewWindow : Form
{
    private const string Home = "https://steam-unlock-preview.invalid/";
    private readonly string report;
    private readonly WebView2 web;
    private byte[] page;
    private bool smokeStarted;
    private bool pageLoaded;
    private int result;

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length != 0 && (args.Length != 2 || args[0] != "--smoke-test")) return 2;
        string reportPath = args.Length == 2 ? Path.GetFullPath(args[1]) : null;
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using (var window = new PreviewWindow(reportPath)) { Application.Run(window); return window.result; }
    }

    private PreviewWindow(string reportPath)
    {
        report = reportPath;
        result = report == null ? 0 : 1;
        Text = "Steam Unlock · 离线体验版（模拟数据）";
        StartPosition = FormStartPosition.Manual;
        AutoScaleMode = AutoScaleMode.None;
        FormBorderStyle = FormBorderStyle.None;
        SetStartupBounds();
        BackColor = Color.FromArgb(23, 24, 25);
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        if (report != null)
        {
            ShowInTaskbar = false;
        }
        web = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = BackColor };
        Controls.Add(web);
        Shown += Initialize;
        Resize += (s, e) => { ApplyChromePadding(); SyncWindowChrome(); };
        HandleCreated += (s, e) => ApplyChromePadding();
    }
}
