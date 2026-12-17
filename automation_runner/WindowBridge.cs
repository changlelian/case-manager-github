// Compiled by Windows PowerShell once per task. Only the locally configured
// application can be bound. Requests never supply a handle or Win32 message.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;

public sealed partial class WindowBridge
{
    delegate bool EnumProc(IntPtr h, IntPtr param);
    [StructLayout(LayoutKind.Sequential)] struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc callback, IntPtr param);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr h, out int pid);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder title, int limit);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder name, int limit);
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h, out Rect r);
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h, int command);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, int flags);
    [DllImport("user32.dll")] static extern IntPtr GetLastActivePopup(IntPtr h);
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
    [DllImport("user32.dll")] static extern IntPtr ChildWindowFromPointEx(IntPtr h, Point p, uint flags);
    [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr h, ref Point p);
    [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr h, ref Point p);
    [DllImport("user32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool PostMessage(IntPtr h, int message, IntPtr wParam, IntPtr lParam);

    readonly IntPtr root;
    readonly Process app;
    IntPtr frame, input;
    int width, height;
    IntPtr evidenceWindow;
    Rect evidenceArea;
    bool acted;

    static int Owner(IntPtr h)
    {
        int pid;
        GetWindowThreadProcessId(h, out pid);
        return pid;
    }

    static string ClassName(IntPtr h)
    {
        var name = new StringBuilder(256);
        GetClassName(h, name, name.Capacity);
        return name.ToString();
    }

    WindowBridge(string exe, string title)
    {
        var matches = new List<IntPtr>();
        EnumWindows(delegate(IntPtr h, IntPtr unused) {
            if (!IsWindowVisible(h) || GetWindow(h, 4) != IntPtr.Zero) return true; // GW_OWNER
            if (String.IsNullOrEmpty(exe)) {
                var text = new StringBuilder(1024);
                GetWindowText(h, text, text.Capacity);
                if (!String.IsNullOrWhiteSpace(title) && text.ToString().Equals(title, StringComparison.OrdinalIgnoreCase))
                    matches.Add(h);
            } else {
                try {
                    using (var proc = Process.GetProcessById(Owner(h))) {
                        if (String.Equals(proc.ProcessName, Path.GetFileNameWithoutExtension(exe), StringComparison.OrdinalIgnoreCase)
                            && String.Equals(proc.MainModule.FileName, exe, StringComparison.OrdinalIgnoreCase))
                            matches.Add(h);
                    }
                } catch (System.ComponentModel.Win32Exception) { }
                  catch (InvalidOperationException) { }
                  catch (ArgumentException) { }
            }
            return true;
        }, IntPtr.Zero);
        if (matches.Count == 0) throw new Exception("未找到目标软件窗口，请核对启动路径或完整窗口标题，并等待界面加载。");
        if (matches.Count != 1) throw new Exception("匹配到多个目标主窗口，请只保留一个再执行。");
        root = matches[0];
        app = Process.GetProcessById(Owner(root));
        // Open and keep a handle so a new process with a reused PID cannot inherit this binding.
        if (app.Handle == IntPtr.Zero) throw new Exception("无法绑定目标进程。");
    }

    void CheckOwner(IntPtr h)
    {
        if (app.HasExited || Owner(h) != app.Id || !IsWindowVisible(h))
            throw new Exception("目标窗口已关闭或进程已变化，已停止隐式操作。");
    }

    IntPtr Current(out Rect r)
    {
        CheckOwner(root);
        if (IsIconic(root)) throw new Exception("目标窗口已最小化，请还原窗口后重试。");
        var h = GetLastActivePopup(root);
        if (h == IntPtr.Zero || !IsWindowVisible(h)) h = root;
        CheckOwner(h);
        if (!IsWindowEnabled(h) || IsIconic(h) || !GetClientRect(h, out r) || r.Right <= 0 || r.Bottom <= 0)
            throw new Exception("目标窗口不可用，请检查阻塞弹窗或窗口大小。");
        return h;
    }

    object Capture(string op)
    {
        Rect r;
        var h = Current(out r);
        if (op == "size") return new { width = r.Right, height = r.Bottom };
        // Midscene can take another screenshot after planning, before the click.
        // Only an action may legitimately have opened a new dialog in between.
        if (op == "capture") {
            bool changed = h != frame || r.Right != width || r.Bottom != height;
            if (changed) input = IntPtr.Zero;
            bool stale = changed && frame != IntPtr.Zero && !acted;
            frame = IntPtr.Zero;
            if (stale) throw new Exception("识别期间目标窗口或尺寸已变化，请保持窗口稳定后重试。");
        }
        using (var image = new Bitmap(r.Right, r.Bottom, PixelFormat.Format32bppRgb))
        using (var stream = new MemoryStream()) {
            using (var graphics = Graphics.FromImage(image)) {
                IntPtr dc = graphics.GetHdc();
                try {
                    // PW_CLIENTONLY | PW_RENDERFULLCONTENT. Never capture other windows.
                    if (!PrintWindow(h, dc, 3)) throw new Exception("目标程序不支持后台窗口截图。");
                } finally { graphics.ReleaseHdc(dc); }
            }
            int first = image.GetPixel(0, 0).ToArgb();
            bool blank = true;
            for (int y = 0; blank && y < image.Height; y += 8)
                for (int x = 0; x < image.Width; x += 8)
                    if (image.GetPixel(x, y).ToArgb() != first) { blank = false; break; }
            if (blank) throw new Exception("目标窗口截图为空，请还原窗口并检查软件是否支持后台截图。");
            image.Save(stream, ImageFormat.Jpeg);
            if (op == "capture") {
                if (input != IntPtr.Zero && GetAncestor(input, 2) != h) input = IntPtr.Zero;
                frame = h;
                width = image.Width;
                height = image.Height;
                acted = false;
            } else {
                // This binding is read-only and must never authorize input.
                evidenceWindow = h;
                evidenceArea = r;
            }
            return new { width = image.Width, height = image.Height, image = Convert.ToBase64String(stream.ToArray()) };
        }
    }

    void CheckFrame()
    {
        Rect r;
        if (Current(out r) != frame || r.Right != width || r.Bottom != height)
            throw new Exception("窗口或尺寸已变化，已取消旧坐标的操作。");
    }

    void Post(IntPtr h, int message, int value, int data)
    {
        CheckOwner(h);
        if (!PostMessage(h, message, new IntPtr(value), new IntPtr(data)))
            throw new Exception("目标窗口拒绝隐式操作，请检查程序和执行器的权限是否一致。");
    }

    static int Pack(Point p) { return (p.Y << 16) | (p.X & 65535); }

    void Pointer(Request request)
    {
        var client = new Point(request.x, request.y);
        if (client.X < 0 || client.Y < 0 || client.X >= width || client.Y >= height)
            throw new Exception("操作坐标超出目标窗口。");
        Point screen = client;
        if (!ClientToScreen(frame, ref screen)) throw new Exception("无法换算窗口坐标。");
        var h = frame;
        // Chromium dispatches mouse events through the top-level Aura widget.
        while (!ClassName(h).StartsWith("Chrome_WidgetWin_", StringComparison.Ordinal)) {
            var child = ChildWindowFromPointEx(h, client, 7);
            if (child == IntPtr.Zero || child == h) break;
            CheckOwner(child);
            h = child;
            client = screen;
            if (!ScreenToClient(h, ref client)) throw new Exception("无法换算控件坐标。");
        }
        CheckFrame();
        int pos = Pack(client);
        Post(h, 0x200, 0, pos); // WM_MOUSEMOVE within the target only
        if (request.op == "hover") return;
        if (request.op == "wheel") {
            Post(h, request.horizontal ? 0x20E : 0x20A, request.delta << 16, Pack(screen));
            return;
        }
        input = h;
        if (request.op == "tap" && ClassName(h).Equals("Button", StringComparison.OrdinalIgnoreCase)) {
            Post(h, 0xF5, 0, 0); // BM_CLICK
            return;
        }
        bool right = request.op == "right";
        Post(h, right ? 0x204 : 0x201, right ? 2 : 1, pos);
        Post(h, right ? 0x205 : 0x202, 0, pos);
        // Chromium treats three clicks at the same position as line selection.
        // A posted Ctrl+A does not change the system modifier state.
        bool selectLine = request.replace && ClassName(h).StartsWith("Chrome_WidgetWin_", StringComparison.Ordinal);
        if (request.op == "double" || selectLine) {
            Post(h, 0x203, 1, pos);
            Post(h, 0x202, 0, pos);
        }
        if (selectLine) {
            Post(h, 0x201, 1, pos);
            Post(h, 0x202, 0, pos);
        }
    }

    public class Request {
        public string op, text;
        public int x, y, delta, key, index, generation;
        public bool horizontal, replace;
    }

    object Dispatch(Request request)
    {
        if (request.op == "processId") {
            CheckOwner(root);
            return app.Id;
        }
        if (request.op == "evidenceControls") {
            var window = evidenceWindow;
            evidenceWindow = IntPtr.Zero;
            if (window == IntPtr.Zero) return new object[0];
            var rows = ReadControls();
            if (window != targetWindow || evidenceArea.Right != targetArea.Right ||
                evidenceArea.Bottom != targetArea.Bottom || !SameWindow()) return new object[0];
            return rows;
        }
        if (request.op != "size" && request.op != "controls") evidenceWindow = IntPtr.Zero;
        if (request.op == "size" || request.op == "capture" || request.op == "evidence") return Capture(request.op);
        if (request.op == "controls") return ReadControls();
        if (request.op == "controlValue") return ValueMatches(request);
        if (request.op == "controlTap" || request.op == "controlInput") return ActivateControl(request);
        CheckFrame();
        switch (request.op) {
            case "tap": case "double": case "right": case "hover": case "wheel":
                Pointer(request);
                break;
            case "key": case "text":
                var h = input == IntPtr.Zero ? frame : input;
                CheckOwner(h);
                if (GetAncestor(h, 2) != frame) throw new Exception("目标输入框已变化。");
                if (request.op == "key") {
                    Post(h, 0x100, request.key, 1);
                    Post(h, 0x101, request.key, unchecked((int)0xC0000001));
                    break;
                }
                if (request.replace) {
                    if (ClassName(h).IndexOf("Edit", StringComparison.OrdinalIgnoreCase) >= 0)
                        Post(h, 0xB1, 0, -1); // EM_SETSEL
                    else if (!ClassName(h).StartsWith("Chrome_WidgetWin_", StringComparison.Ordinal))
                        throw new Exception("当前控件不支持后台覆盖输入。");
                    if (request.text.Length == 0) {
                        Post(h, 0x100, 8, 0x000E0001); // VK_BACK
                        Post(h, 0x101, 8, unchecked((int)0xC00E0001));
                    }
                }
                foreach (char c in request.text) Post(h, 0x102, c, 1);
                break;
            default: throw new Exception("不支持该窗口操作。");
        }
        acted = true;
        return true;
    }

    public static void Run()
    {
        Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
        SetThreadDpiAwarenessContext(new IntPtr(-4)); // per-monitor DPI, physical client pixels
        var json = new JavaScriptSerializer { MaxJsonLength = 16000000 };
        WindowBridge bridge = null;
        string line;
        while ((line = Console.ReadLine()) != null) {
            try {
                if (bridge == null) bridge = new WindowBridge(Environment.GetEnvironmentVariable("APP_EXE"), Environment.GetEnvironmentVariable("APP_TITLE"));
                Console.WriteLine(json.Serialize(new { value = bridge.Dispatch(json.Deserialize<Request>(line)) }));
            } catch (Exception e) {
                Console.WriteLine(json.Serialize(new { error = e.Message }));
            }
        }
    }
}
