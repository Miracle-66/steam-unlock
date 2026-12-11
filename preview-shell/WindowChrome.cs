using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

internal sealed partial class PreviewWindow
{
    private const int WmNcCalcSize = 0x0083, WmNcHitTest = 0x0084, WmGetMinMaxInfo = 0x0024;
    private const int WmDpiChanged = 0x02e0, WmSettingChange = 0x001a, WmDisplayChange = 0x007e;
    private const int WsThickFrame = 0x00040000, WsSysMenu = 0x00080000, WsMinimizeBox = 0x00020000, WsMaximizeBox = 0x00010000;
    private const int HtClient = 1;
    private bool recovering;
    private Rectangle restoredBounds;
    private const int WmSysCommand=0x0112, ScMaximize=0xf030, ScRestore=0xf120;

    [StructLayout(LayoutKind.Sequential)] private struct XY { public int X, Y; public XY(int x, int y) { X = x; Y = y; } }
    [StructLayout(LayoutKind.Sequential)] private struct Rect { public int Left, Top, Right, Bottom; public Rectangle Value { get { return Rectangle.FromLTRB(Left, Top, Right, Bottom); } } }
    [StructLayout(LayoutKind.Sequential)] private struct MonitorInfo { public int Size; public Rect Monitor, Work; public uint Flags; }
    [StructLayout(LayoutKind.Sequential)] private struct MinMax { public XY Reserved, MaxSize, MaxPosition, MinTrack, MaxTrack; }
    [DllImport("user32.dll")] private static extern IntPtr MonitorFromPoint(XY p, int flags);
    [DllImport("user32.dll")] private static extern IntPtr MonitorFromWindow(IntPtr hwnd, int flags);
    [DllImport("user32.dll", CharSet = CharSet.Auto)] private static extern bool GetMonitorInfo(IntPtr monitor, ref MonitorInfo info);
    [DllImport("user32.dll")] private static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int width, int height, uint flags);
    [DllImport("user32.dll")] private static extern bool GetWindowRect(IntPtr hwnd, out Rect rect);
    [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr hwnd, out Rect rect);
    [DllImport("user32.dll")] private static extern uint GetDpiForWindow(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern IntPtr GetWindowDpiAwarenessContext(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool AreDpiAwarenessContextsEqual(IntPtr a, IntPtr b);
    [DllImport("shcore.dll")] private static extern int GetDpiForMonitor(IntPtr monitor, int kind, out uint x, out uint y);

    protected override CreateParams CreateParams
    {
        get { var cp = base.CreateParams; cp.Style |= WsThickFrame | WsSysMenu | WsMinimizeBox | WsMaximizeBox; return cp; }
    }

    private static MonitorInfo ReadMonitor(IntPtr monitor)
    {
        var info = new MonitorInfo { Size = Marshal.SizeOf(typeof(MonitorInfo)) };
        if (!GetMonitorInfo(monitor, ref info)) throw new InvalidOperationException("无法读取当前屏幕的可用工作区。");
        return info;
    }

    private static uint ReadMonitorDpi(IntPtr monitor)
    {
        uint x, y;
        try { if (GetDpiForMonitor(monitor, 0, out x, out y) == 0 && x > 0) return x; }
        catch (EntryPointNotFoundException) { } catch (DllNotFoundException) { }
        return 96;
    }
    private static int Pixels(int logical, uint dpi) { return (int)Math.Round(logical * dpi / 96.0); }
    private uint WindowDpi() { try { var dpi = GetDpiForWindow(Handle); if (dpi > 0) return dpi; } catch (EntryPointNotFoundException) { } return ReadMonitorDpi(MonitorFromWindow(Handle, 2)); }

    internal static Rectangle StartupBounds(Rectangle area, uint dpi)
    {
        int xGap = Math.Min(Pixels(12, dpi), Math.Max(0, (area.Width - 1) / 2));
        int yGap = Math.Min(Pixels(12, dpi), Math.Max(0, (area.Height - 1) / 2));
        int width = Math.Min(Pixels(1160, dpi), area.Width - 2 * xGap);
        int height = Math.Min(Pixels(780, dpi), area.Height - 2 * yGap);
        return new Rectangle(area.Left + (area.Width - width) / 2, area.Top + (area.Height - height) / 2, width, height);
    }

    private void SetStartupBounds()
    {
        Point pointer = Cursor.Position;
        IntPtr monitor = MonitorFromPoint(new XY(pointer.X, pointer.Y), 2);
        Bounds = StartupBounds(ReadMonitor(monitor).Work.Value, ReadMonitorDpi(monitor));
    }

    private void FitCurrentWorkArea()
    {
        if (recovering || !IsHandleCreated || WindowState != FormWindowState.Normal) return;
        var area = ReadMonitor(MonitorFromWindow(Handle, 2)).Work.Value;
        var original = Bounds;
        int width = Math.Min(original.Width, area.Width), height = Math.Min(original.Height, area.Height);
        var adjusted = new Rectangle(Math.Max(area.Left, Math.Min(original.Left, area.Right - width)),
            Math.Max(area.Top, Math.Min(original.Top, area.Bottom - height)), width, height);
        if (adjusted == original) return;
        recovering = true;
        try { Bounds = adjusted; } finally { recovering = false; }
    }

    private void SaveNormalBounds()
    {
        Rect bounds;
        if (WindowState == FormWindowState.Normal && GetWindowRect(Handle, out bounds)) restoredBounds = bounds.Value;
    }
    private void RestoreNormalBounds()
    {
        if (restoredBounds.IsEmpty || WindowState != FormWindowState.Normal) return;
        var rect=restoredBounds;
        SetWindowPos(Handle, IntPtr.Zero, rect.X, rect.Y, rect.Width, rect.Height, 0x0004 | 0x0010);
        FitCurrentWorkArea();
    }
    private void ApplyChromePadding()
    {
        if (!IsHandleCreated || IsDisposed) return;
        var next = WindowState == FormWindowState.Normal ? new Padding(Pixels(4, WindowDpi())) : Padding.Empty;
        if (Padding != next) Padding = next;
    }
    protected override void WndProc(ref Message m)
    {
        if (m.Msg == WmSysCommand)
        {
            int command = (int)(m.WParam.ToInt64() & 0xfff0);
            if (command == ScMaximize) SaveNormalBounds();
            if (command == ScRestore && WindowState == FormWindowState.Maximized)
            {
                base.WndProc(ref m); RestoreNormalBounds(); return;
            }
        }
        if (m.Msg == WmNcCalcSize) { m.Result = IntPtr.Zero; return; }
        if (m.Msg == WmGetMinMaxInfo && m.HWnd != IntPtr.Zero && m.LParam != IntPtr.Zero)
        {
            base.WndProc(ref m);
            var monitor = ReadMonitor(MonitorFromWindow(m.HWnd, 2));
            var limits = (MinMax)Marshal.PtrToStructure(m.LParam, typeof(MinMax));
            int width = monitor.Work.Right - monitor.Work.Left, height = monitor.Work.Bottom - monitor.Work.Top;
            limits.MaxPosition = new XY(monitor.Work.Left - monitor.Monitor.Left, monitor.Work.Top - monitor.Monitor.Top);
            limits.MaxSize = new XY(width, height);
            uint dpi = ReadMonitorDpi(MonitorFromWindow(m.HWnd, 2));
            limits.MinTrack = new XY(Math.Min(width, Pixels(520, dpi)), Math.Min(height, Pixels(460, dpi)));
            Marshal.StructureToPtr(limits, m.LParam, false);
            return;
        }
        if (m.Msg == WmDpiChanged && m.LParam != IntPtr.Zero)
        {
            var suggested = ((Rect)Marshal.PtrToStructure(m.LParam, typeof(Rect))).Value;
            base.WndProc(ref m);
            if (WindowState == FormWindowState.Normal) { Bounds = suggested; FitCurrentWorkArea(); }
            ApplyChromePadding();
            return;
        }
        if (m.Msg == WmNcHitTest)
        {
            base.WndProc(ref m);
            if (WindowState != FormWindowState.Normal || m.Result.ToInt64() != HtClient) return;
            long packed = m.LParam.ToInt64();
            Point p = PointToClient(new Point(unchecked((short)packed), unchecked((short)(packed >> 16))));
            int edge = Pixels(5, WindowDpi());
            bool l = p.X < edge, r = p.X >= ClientSize.Width - edge, t = p.Y < edge, b = p.Y >= ClientSize.Height - edge;
            int hit = t ? l ? 13 : r ? 14 : 12 : b ? l ? 16 : r ? 17 : 15 : l ? 10 : r ? 11 : HtClient;
            m.Result = new IntPtr(hit);
            return;
        }
        base.WndProc(ref m);
        if ((m.Msg == WmSettingChange || m.Msg == WmDisplayChange) && Visible) FitCurrentWorkArea();
    }

    private void OnWindowCommand(object sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (args.Source != Home) return;
        string command;
        try { command = args.TryGetWebMessageAsString(); } catch (ArgumentException) { return; }
        switch (command)
        {
            case "window:minimize": WindowState = FormWindowState.Minimized; break;
            case "window:toggle-maximize":
                if (WindowState == FormWindowState.Maximized) { WindowState = FormWindowState.Normal; RestoreNormalBounds(); }
                else { SaveNormalBounds(); WindowState = FormWindowState.Maximized; }
                break;
            case "window:close": Close(); break;
        }
    }
    private async void SyncWindowChrome()
    {
        if (!pageLoaded || IsDisposed || web.CoreWebView2 == null) return;
        try { await RunJs("window.updateWindowChrome(" + (WindowState == FormWindowState.Maximized ? "true" : "false") + ")"); }
        catch (InvalidOperationException) { }
        catch (COMException) { }
    }
}
