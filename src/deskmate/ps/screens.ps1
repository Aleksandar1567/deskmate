# Screens (laptop panel vs external monitors) and moving the browser window.
#
# Windows numbers screens \\.\DISPLAY1, \\.\DISPLAY2, ... in no useful order.
# To tell the laptop panel apart, deskmate reads each screen's model code
# (e.g. "BOE0812") and asks WMI how that model is connected: built-in panels
# report an internal connection, monitors report HDMI, DisplayPort, ...

$ScreensSource = @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

namespace Deskmate
{
    public class ScreenInfo
    {
        public string Device;
        public string Model;
        public bool Primary;
        public int Left, Top, Width, Height;
    }

    public static class Screens
    {
        [StructLayout(LayoutKind.Sequential)]
        struct Rect { public int Left, Top, Right, Bottom; }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct MonitorInfoEx
        {
            public int Size;
            public Rect Monitor;
            public Rect Work;
            public uint Flags;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)]
            public string Device;
        }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct DisplayDevice
        {
            public int Size;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string Name;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Description;
            public uint State;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Id;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Key;
        }

        delegate bool MonitorEnumProc(IntPtr monitor, IntPtr hdc, IntPtr rect, IntPtr data);

        [DllImport("user32.dll")]
        static extern bool EnumDisplayMonitors(IntPtr hdc, IntPtr clip, MonitorEnumProc proc, IntPtr data);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern bool GetMonitorInfo(IntPtr monitor, ref MonitorInfoEx info);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern bool EnumDisplayDevices(string device, uint index, ref DisplayDevice info, uint flags);
        [DllImport("user32.dll")]
        static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")]
        static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
        [DllImport("user32.dll")]
        static extern bool ShowWindow(IntPtr window, int command);
        [DllImport("user32.dll")]
        static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, uint flags);
        [DllImport("user32.dll")]
        static extern bool SetForegroundWindow(IntPtr window);

        const uint Primary = 1;          // MONITORINFOF_PRIMARY
        const int Restore = 9;           // SW_RESTORE
        const int Maximize = 3;          // SW_MAXIMIZE
        const uint NoZOrder = 0x4;       // SWP_NOZORDER

        public static List<ScreenInfo> List()
        {
            var screens = new List<ScreenInfo>();
            MonitorEnumProc collect = (monitor, hdc, rect, data) =>
            {
                var info = new MonitorInfoEx();
                info.Size = Marshal.SizeOf(typeof(MonitorInfoEx));
                if (!GetMonitorInfo(monitor, ref info)) return true;
                var device = new DisplayDevice();
                device.Size = Marshal.SizeOf(typeof(DisplayDevice));
                string model = "";
                // Id looks like MONITOR\BOE0812\{4d36e96e-...}\0001
                if (EnumDisplayDevices(info.Device, 0, ref device, 0) && device.Id != null)
                {
                    var parts = device.Id.Split('\\');
                    if (parts.Length > 1) model = parts[1];
                }
                screens.Add(new ScreenInfo
                {
                    Device = info.Device,
                    Model = model,
                    Primary = (info.Flags & Primary) != 0,
                    Left = info.Work.Left,
                    Top = info.Work.Top,
                    Width = info.Work.Right - info.Work.Left,
                    Height = info.Work.Bottom - info.Work.Top,
                });
                return true;
            };
            EnumDisplayMonitors(IntPtr.Zero, IntPtr.Zero, collect, IntPtr.Zero);
            GC.KeepAlive(collect);
            return screens;
        }

        public static IntPtr Foreground() { return GetForegroundWindow(); }

        public static int ProcessOf(IntPtr window)
        {
            uint process;
            GetWindowThreadProcessId(window, out process);
            return (int)process;
        }

        // Puts the window inside the screen's work area, then maximizes it there.
        // Only the top-left point has to land on the right screen; maximizing
        // does the rest, so differing display scaling does not matter.
        public static void MoveTo(IntPtr window, ScreenInfo screen)
        {
            ShowWindow(window, Restore);
            SetWindowPos(window, IntPtr.Zero, screen.Left + 40, screen.Top + 40,
                Math.Max(400, screen.Width / 2), Math.Max(300, screen.Height / 2), NoZOrder);
            ShowWindow(window, Maximize);
            SetForegroundWindow(window);
        }
    }
}
'@

# Model codes of built-in panels, from how WMI says each display is connected.
function Get-InternalModels {
    # VideoOutputTechnology: 0x80000000 internal, 6 LVDS, 11 embedded DisplayPort, 13 embedded UDI
    $internal = 2147483648, 6, 11, 13
    try {
        @(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorConnectionParams |
            Where-Object { $_.VideoOutputTechnology -in $internal } |
            ForEach-Object { ($_.InstanceName -split '\\')[1] })
    }
    catch { @() }
}

function Get-Screens {
    Import-Native $ScreensSource
    $internal = Get-InternalModels
    @([Deskmate.Screens]::List() | ForEach-Object {
        [ordered]@{
            screen  = if ($_.Model -and $internal -contains $_.Model) { 'laptop' } else { 'external' }
            device  = $_.Device
            primary = $_.Primary
            width   = $_.Width
            height  = $_.Height
            _info   = $_
        }
    })
}

# Process name of the default web browser, from the https handler's ProgId.
function Get-DefaultBrowser {
    $key = 'HKCU:\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice'
    $progId = (Get-ItemProperty -Path $key -ErrorAction SilentlyContinue).ProgId
    switch -Wildcard ($progId) {
        'ChromeHTML*'  { 'chrome' }
        'MSEdge*'      { 'msedge' }
        'Firefox*'     { 'firefox' }
        'Opera*'       { 'opera' }
        'Brave*'       { 'brave' }
        'Vivaldi*'     { 'vivaldi' }
        default        { $null }
    }
}

$KnownBrowsers = 'chrome', 'msedge', 'firefox', 'opera', 'brave', 'vivaldi'

# Finds the browser window that just opened a link. Usually the browser comes to
# the front; if Windows blocks that (focus-stealing prevention), fall back to the
# browser's main window.
function Find-BrowserWindow([string]$Browser) {
    $names = if ($Browser) { @($Browser) } else { $KnownBrowsers }
    $deadline = (Get-Date).AddSeconds(5)
    while ((Get-Date) -lt $deadline) {
        $window = [Deskmate.Screens]::Foreground()
        $process = Get-Process -Id ([Deskmate.Screens]::ProcessOf($window)) -ErrorAction SilentlyContinue
        if ($process -and $process.ProcessName -in $names) { return $window }
        Start-Sleep -Milliseconds 150
    }
    $main = Get-Process -Name $names -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero } | Select-Object -First 1
    if ($main) { return $main.MainWindowHandle }
    $null
}

# $Screen: 'laptop' or 'external'
function Move-BrowserToScreen([string]$Screen) {
    Import-Native $ScreensSource
    $target = Get-Screens | Where-Object { $_.screen -eq $Screen } | Select-Object -First 1
    if (-not $target) { throw "No $Screen screen is connected." }
    $window = Find-BrowserWindow (Get-DefaultBrowser)
    if (-not $window) { throw 'The page opened, but the browser window could not be found to move it.' }
    [Deskmate.Screens]::MoveTo($window, $target._info)
}

function Get-ScreenList {
    @{ screens = @(Get-Screens | ForEach-Object { $_.Remove('_info'); $_ }) }
}
