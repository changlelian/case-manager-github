// UI Automation is used only to inspect the bound client area. No desktop-wide
// search, global mouse, focus change, InvokePattern or ValuePattern.SetValue.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Automation;

public sealed partial class WindowBridge
{
    sealed class Target {
        public AutomationElement element;
        public System.Windows.Rect bounds;
        public string role, id, label;
    }

    readonly List<Target> targets = new List<Target>();
    IntPtr targetWindow;
    Rect targetArea;
    int generation;
    bool consumed;

    static string Digest(string text)
    {
        if (String.IsNullOrWhiteSpace(text)) return null;
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(text.Trim()))).Replace("-", "").ToLowerInvariant();
    }

    static string Caption(AutomationElement.AutomationElementInformation info)
    {
        var name = info.Name ?? "";
        if (info.ControlType == ControlType.Button && Regex.IsMatch(name, @"^当前工件库[：:]"))
            return "当前工件库下拉框";
        if (info.ControlType == ControlType.Edit && String.IsNullOrWhiteSpace(name)) name = info.HelpText ?? "";
        return name.Trim();
    }

    static string Label(AutomationElement.AutomationElementInformation info) { return Digest(Caption(info)); }

    // Never return input values, list items, document titles or a selected record.
    // Only short, static control captions and explicit form headings are eligible.
    static string StaticName(string name)
    {
        if (String.IsNullOrEmpty(name) || !Regex.IsMatch(name, @"^[一-鿿]{2,24}$") ||
            Regex.IsMatch(name, "密码|口令|密钥|凭证|令牌|验证码|账号|手机号|身份证")) return null;
        return name;
    }

    sealed class VisibleControl {
        public int generation, index, x, y, w, h;
        public string role, id, label, parent, hint, heading, currentDigest;
        public bool? expanded;
        public bool? enabled;
    }

    // UIA defaults an unsupported ExpandCollapse property to Collapsed. Request
    // the unsupported sentinel instead, and never treat transient states as closed.
    static bool? Expanded(AutomationElement element)
    {
        object value = element.GetCachedPropertyValue(ExpandCollapsePattern.ExpandCollapseStateProperty, true);
        if (ExpandCollapseState.Expanded.Equals(value)) return true;
        if (ExpandCollapseState.Collapsed.Equals(value)) return false;
        return null;
    }

    string heading;
    bool multipleHeadings;

    static CacheRequest Properties(TreeScope scope)
    {
        var cache = new CacheRequest { TreeScope = scope, TreeFilter = Automation.ControlViewCondition };
        foreach (var prop in new [] {
            AutomationElement.ProcessIdProperty, AutomationElement.ControlTypeProperty,
            AutomationElement.NameProperty, AutomationElement.AutomationIdProperty, AutomationElement.ClassNameProperty,
            AutomationElement.HelpTextProperty, AutomationElement.IsOffscreenProperty, AutomationElement.IsEnabledProperty,
            AutomationElement.IsPasswordProperty, AutomationElement.BoundingRectangleProperty,
            ExpandCollapsePattern.ExpandCollapseStateProperty
        }) cache.Add(prop);
        return cache;
    }

    // A single provider call for the subtree avoids one cross-process call per property.
    void Collect(AutomationElement element, string parent, Point origin, List<VisibleControl> result, int depth)
    {
        if (depth > 64 || result.Count >= 512) throw new InvalidOperationException();
        var info = element.Cached;
        if (info.ProcessId != app.Id || info.IsPassword) return;
        var type = info.ControlType;
        var bounds = info.BoundingRectangle;
        if (!info.IsOffscreen && !bounds.IsEmpty && (type == ControlType.Window && targetWindow != root ||
                type == ControlType.Text && Regex.IsMatch(info.Name ?? "", @"^(新建|编辑|复制|添加|创建|修改).{1,15}$"))) {
            var title = StaticName(info.Name);
            if (title != null && heading != title) {
                if (heading != null) multipleHeadings = true;
                heading = title;
            }
        }
        if (!info.IsOffscreen && !bounds.IsEmpty && bounds.Width > 1 && bounds.Height > 1 &&
            (type == ControlType.Button || type == ControlType.Edit || type == ControlType.MenuItem ||
             type == ControlType.TabItem || type == ControlType.ListItem || type == ControlType.TreeItem ||
             type == ControlType.CheckBox || type == ControlType.RadioButton || type == ControlType.ComboBox ||
             type == ControlType.Hyperlink || type == ControlType.SplitButton || type == ControlType.Slider)) {
            int x = (int)Math.Round(bounds.Left) - origin.X, y = (int)Math.Round(bounds.Top) - origin.Y;
            int w = (int)Math.Round(bounds.Width), h = (int)Math.Round(bounds.Height);
            if (x >= 0 && y >= 0 && x + w <= targetArea.Right && y + h <= targetArea.Bottom) {
                var item = new Target { element = element, bounds = bounds, role = type.ProgrammaticName.Substring(12),
                    id = Digest(info.AutomationId), label = Label(info) };
                string hint = null;
                if (type == ControlType.Button || type == ControlType.MenuItem || type == ControlType.TabItem ||
                    type == ControlType.CheckBox || type == ControlType.RadioButton)
                    hint = StaticName(Caption(info));
                if (type == ControlType.Edit && Caption(info).StartsWith("请输入", StringComparison.Ordinal))
                    hint = StaticName(Caption(info));
                result.Add(new VisibleControl { generation = generation, index = targets.Count,
                    role = item.role, id = item.id, label = item.label, hint = hint,
                    expanded = type == ControlType.ComboBox || type == ControlType.Button ? Expanded(element) : null,
                    currentDigest = type == ControlType.Button && Regex.IsMatch(info.Name ?? "", @"^当前工件库[：:]")
                        ? Digest(info.Name.Substring(6)) : null,
                    // Do not mistake UIA's default value for a reported enabled state.
                    enabled = element.GetCachedPropertyValue(AutomationElement.IsEnabledProperty, true) as bool?,
                    parent = Digest(parent), x = x, y = y, w = w, h = h });
                targets.Add(item);
            }
        }
        var children = element.CachedChildren;
        if (children == null) return;
        string group = parent;
        if (type != ControlType.Document && type != ControlType.Window && type != ControlType.Pane &&
            (!String.IsNullOrEmpty(info.AutomationId) || !String.IsNullOrEmpty(info.ClassName) ||
              (type == ControlType.Group && !String.IsNullOrEmpty(info.Name)))) {
            group = type.ProgrammaticName + "|" + info.AutomationId + "|" + info.ClassName +
                (type == ControlType.Group ? "|" + info.Name : "");
        }
        foreach (AutomationElement child in children) Collect(child, group, origin, result, depth + 1);
    }

    object ReadControls()
    {
        targets.Clear();
        generation++;
        consumed = false;
        targetWindow = Current(out targetArea);
        Point origin = Point.Empty;
        if (!ClientToScreen(targetWindow, ref origin)) return new object[0];
        var result = new List<VisibleControl>();
        heading = null;
        multipleHeadings = false;
        try {
            var tree = AutomationElement.FromHandle(targetWindow).GetUpdatedCache(Properties(TreeScope.Subtree));
            Collect(tree, null, origin, result, 0);
            if (heading != null && !multipleHeadings && (targetWindow != root || result.Exists(r => r.role == "Edit")))
                foreach (var row in result) row.heading = heading;
        } catch (Exception) {
            // Unsupported or stale provider. Never return a partially enumerated tree.
            result.Clear();
            targets.Clear();
        }
        return result;
    }

    bool SameWindow()
    {
        Rect area;
        return Current(out area) == targetWindow && targetArea.Right == area.Right && targetArea.Bottom == area.Bottom;
    }

    Target Lookup(Request request)
    {
        return request.generation == generation && request.index >= 0 && request.index < targets.Count &&
            SameWindow() ? targets[request.index] : null;
    }

    bool ValueMatches(Request request)
    {
        Target item = Lookup(request);
        if (item == null || item.role != "Edit") return false;
        try {
            var info = item.element.Current;
            if (info.ProcessId != app.Id || info.IsPassword || info.IsOffscreen || !info.IsEnabled) return false;
            object pattern;
            return item.element.TryGetCurrentPattern(ValuePattern.Pattern, out pattern) &&
                ((ValuePattern)pattern).Current.Value == request.text;
        } catch (Exception) { return false; }
    }

    // false always means nothing has been posted. Any error after dispatch must
    // propagate: replaying with a different locator could send the action twice.
    bool ActivateControl(Request request)
    {
        Target item = Lookup(request);
        bool edit = request.op == "controlInput";
        if (item == null || consumed || edit != (item.role == "Edit") ||
            (edit && (String.IsNullOrEmpty(request.text) || request.text.Length > 512))) return false;
        consumed = true;
        try {
            var info = item.element.GetUpdatedCache(Properties(TreeScope.Element)).Cached;
            if (info.ProcessId != app.Id || info.IsOffscreen || info.IsPassword || !info.IsEnabled ||
                info.BoundingRectangle != item.bounds || Digest(info.AutomationId) != item.id ||
                Label(info) != item.label || info.ControlType.ProgrammaticName != "ControlType." + item.role) return false;
            if (edit) {
                object pattern;
                if (!item.element.TryGetCurrentPattern(ValuePattern.Pattern, out pattern) ||
                    ((ValuePattern)pattern).Current.IsReadOnly) return false;
            }
        } catch (Exception) { return false; }
        var point = new Point((int)(item.bounds.Left + item.bounds.Width / 2), (int)(item.bounds.Top + item.bounds.Height / 2));
        if (!ScreenToClient(targetWindow, ref point) || !SameWindow()) return false;
        if (frame != IntPtr.Zero && !acted && (frame != targetWindow || width != targetArea.Right || height != targetArea.Bottom))
            throw new Exception("识别期间窗口发生变化，已停止控件操作。");
        frame = targetWindow;
        width = targetArea.Right;
        height = targetArea.Bottom;
        input = IntPtr.Zero;
        Dispatch(new Request { op = "tap", x = point.X, y = point.Y, replace = edit });
        if (edit) Dispatch(new Request { op = "text", text = request.text, replace = true });
        return true;
    }
}
