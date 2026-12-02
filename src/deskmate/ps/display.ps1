# Screen brightness.
#
# Laptop panel: WMI (WmiMonitorBrightness), the same path Windows' own slider uses.
# External monitors: DDC/CI over the video cable (VCP code 0x10, luminance).
# Most monitors support DDC/CI; some ship with it switched off in their OSD menu.

$DdcSource = @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;

namespace Deskmate
{
    public class DdcMonitor
    {
        public string Name;
        public int Brightness;
    }

    public static class Ddc
    {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct PhysicalMonitor
        {
            public IntPtr Handle;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)]
            public string Description;
        }

        delegate bool MonitorEnumProc(IntPtr monitor, IntPtr hdc, IntPtr rect, IntPtr data);

        [DllImport("user32.dll")]
        static extern bool EnumDisplayMonitors(IntPtr hdc, IntPtr clip, MonitorEnumProc proc, IntPtr data);
        [DllImport("dxva2.dll")]
        static extern bool GetNumberOfPhysicalMonitorsFromHMONITOR(IntPtr monitor, out uint count);
        [DllImport("dxva2.dll")]
        static extern bool GetPhysicalMonitorsFromHMONITOR(IntPtr monitor, uint count, [Out] PhysicalMonitor[] monitors);
        [DllImport("dxva2.dll")]
        static extern bool DestroyPhysicalMonitor(IntPtr monitor);
        [DllImport("dxva2.dll")]
        static extern bool GetVCPFeatureAndVCPFeatureReply(IntPtr monitor, byte code, IntPtr type, out uint current, out uint maximum);
        [DllImport("dxva2.dll")]
        static extern bool SetVCPFeature(IntPtr monitor, byte code, uint value);

        const byte Luminance = 0x10;

        static List<PhysicalMonitor> Open()
        {
            var found = new List<PhysicalMonitor>();
            MonitorEnumProc collect = (monitor, hdc, rect, data) =>
            {
                uint count;
                if (GetNumberOfPhysicalMonitorsFromHMONITOR(monitor, out count) && count > 0)
                {
                    var batch = new PhysicalMonitor[count];
                    if (GetPhysicalMonitorsFromHMONITOR(monitor, count, batch)) found.AddRange(batch);
                }
                return true;
            };
            EnumDisplayMonitors(IntPtr.Zero, IntPtr.Zero, collect, IntPtr.Zero);
            GC.KeepAlive(collect);
            return found;
        }

        // DDC/CI is a slow serial bus and monitors drop requests now and then.
        static bool Read(IntPtr handle, out uint current, out uint maximum)
        {
            for (int attempt = 0; attempt < 3; attempt++)
            {
                if (GetVCPFeatureAndVCPFeatureReply(handle, Luminance, IntPtr.Zero, out current, out maximum) && maximum > 0)
                    return true;
                Thread.Sleep(40);
            }
            current = 0;
            maximum = 0;
            return false;
        }

        static bool Write(IntPtr handle, uint value)
        {
            for (int attempt = 0; attempt < 3; attempt++)
            {
                if (SetVCPFeature(handle, Luminance, value)) return true;
                Thread.Sleep(40);
            }
            return false;
        }

        static int ToPercent(uint value, uint maximum)
        {
            return (int)Math.Round(100.0 * value / maximum);
        }

        // Applies a change to every monitor that answers DDC/CI and returns their
        // brightness afterwards. Laptop panels do not answer, so they are skipped.
        // relative = false: value is the new brightness in percent.
        // relative = true:  value is added to each monitor's current brightness.
        // apply = false: only read.
        public static List<DdcMonitor> Apply(int value, bool relative, bool apply)
        {
            var result = new List<DdcMonitor>();
            var monitors = Open();
            try
            {
                foreach (var monitor in monitors)
                {
                    uint current, maximum;
                    if (!Read(monitor.Handle, out current, out maximum)) continue;
                    int percent = ToPercent(current, maximum);
                    if (apply)
                    {
                        int target = Math.Max(0, Math.Min(100, relative ? percent + value : value));
                        uint raw = (uint)Math.Round(target * maximum / 100.0);
                        if (Write(monitor.Handle, raw)) percent = target;
                    }
                    result.Add(new DdcMonitor { Name = monitor.Description, Brightness = percent });
                }
            }
            finally
            {
                foreach (var monitor in monitors) DestroyPhysicalMonitor(monitor.Handle);
            }
            return result;
        }
    }
}
'@

function Get-LaptopBrightness {
    try {
        $state = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness |
            Select-Object -First 1
        if ($state) { return [int]$state.CurrentBrightness }
    }
    catch { }
    return $null
}

function Set-LaptopBrightness([int]$Level) {
    $methods = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods |
        Select-Object -First 1
    Invoke-CimMethod -InputObject $methods -MethodName WmiSetBrightness `
        -Arguments @{ Timeout = [uint32]0; Brightness = [byte]$Level } | Out-Null
}

function ConvertTo-DisplayList($Laptop, $External) {
    $displays = @()
    if ($null -ne $Laptop) {
        $displays += [ordered]@{ display = 'laptop'; name = 'Built-in display'; brightness = $Laptop }
    }
    foreach ($monitor in $External) {
        $displays += [ordered]@{ display = 'external'; name = $monitor.Name; brightness = $monitor.Brightness }
    }
    $displays
}

function Get-Brightness {
    Import-Native $DdcSource
    $external = [Deskmate.Ddc]::Apply(0, $true, $false)
    @{ displays = @(ConvertTo-DisplayList (Get-LaptopBrightness) $external) }
}

# $A.display: 'all' | 'laptop' | 'external'
# $A.level:   new brightness 0-100, or $null
# $A.change:  amount to add (negative = darker), used when level is $null
function Set-Brightness($A) {
    $relative = $null -eq $A.level
    $value = if ($relative) { [int]$A.change } else { [int]$A.level }

    $laptop = $null
    if ($A.display -in 'all', 'laptop') {
        $laptop = Get-LaptopBrightness
        if ($null -ne $laptop) {
            $target = if ($relative) { Limit-Percent ($laptop + $value) } else { Limit-Percent $value }
            Set-LaptopBrightness $target
            $laptop = Get-LaptopBrightness
        }
        elseif ($A.display -eq 'laptop') {
            throw 'No built-in display with adjustable brightness was found.'
        }
    }

    $external = @()
    if ($A.display -in 'all', 'external') {
        Import-Native $DdcSource
        $external = [Deskmate.Ddc]::Apply($value, $relative, $true)
        if ($external.Count -eq 0 -and $A.display -eq 'external') {
            throw 'No external monitor answered over DDC/CI. Turn DDC/CI on in the monitor''s on-screen menu.'
        }
    }

    $displays = @(ConvertTo-DisplayList $laptop $external)
    if ($displays.Count -eq 0) { throw 'No display with adjustable brightness was found.' }
    @{ displays = $displays }
}
