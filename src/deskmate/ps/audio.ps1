# Master volume and media keys.
#
# Volume goes through the Windows Core Audio API (IAudioEndpointVolume) on the
# default playback device, the same control as the speaker icon in the taskbar.
# Media keys are sent as virtual key presses, which every music and video
# player (Spotify, browsers, VLC, ...) listens to.

$AudioSource = @'
using System;
using System.Runtime.InteropServices;

namespace Deskmate
{
    // Only the methods deskmate calls matter; the others keep their place
    // in the COM vtable, so their order must match the Windows header.
    [Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioEndpointVolume
    {
        int RegisterControlChangeNotify(IntPtr notify);
        int UnregisterControlChangeNotify(IntPtr notify);
        int GetChannelCount(out uint count);
        int SetMasterVolumeLevel(float levelDb, ref Guid context);
        int SetMasterVolumeLevelScalar(float level, ref Guid context);
        int GetMasterVolumeLevel(out float levelDb);
        int GetMasterVolumeLevelScalar(out float level);
        int SetChannelVolumeLevel(uint channel, float levelDb, ref Guid context);
        int SetChannelVolumeLevelScalar(uint channel, float level, ref Guid context);
        int GetChannelVolumeLevel(uint channel, out float levelDb);
        int GetChannelVolumeLevelScalar(uint channel, out float level);
        int SetMute([MarshalAs(UnmanagedType.Bool)] bool mute, ref Guid context);
        int GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
    }

    [Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDevice
    {
        int Activate(ref Guid iid, int context, IntPtr parameters, [MarshalAs(UnmanagedType.IUnknown)] out object endpoint);
    }

    [Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDeviceEnumerator
    {
        int EnumAudioEndpoints(int dataFlow, int stateMask, out IntPtr devices);
        int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint);
    }

    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
    class MMDeviceEnumerator { }

    public static class Audio
    {
        const int Render = 0;      // eRender: playback devices
        const int Multimedia = 1;  // eMultimedia: the device music and video play on
        const int ClsctxAll = 23;

        static IAudioEndpointVolume Endpoint()
        {
            var devices = (IMMDeviceEnumerator)new MMDeviceEnumerator();
            IMMDevice device;
            Marshal.ThrowExceptionForHR(devices.GetDefaultAudioEndpoint(Render, Multimedia, out device));
            Guid iid = typeof(IAudioEndpointVolume).GUID;
            object endpoint;
            Marshal.ThrowExceptionForHR(device.Activate(ref iid, ClsctxAll, IntPtr.Zero, out endpoint));
            return (IAudioEndpointVolume)endpoint;
        }

        public static int GetVolume()
        {
            float level;
            Marshal.ThrowExceptionForHR(Endpoint().GetMasterVolumeLevelScalar(out level));
            return (int)Math.Round(level * 100);
        }

        public static void SetVolume(int percent)
        {
            Guid context = Guid.Empty;
            float level = Math.Max(0, Math.Min(100, percent)) / 100f;
            Marshal.ThrowExceptionForHR(Endpoint().SetMasterVolumeLevelScalar(level, ref context));
        }

        public static bool GetMute()
        {
            bool mute;
            Marshal.ThrowExceptionForHR(Endpoint().GetMute(out mute));
            return mute;
        }

        public static void SetMute(bool mute)
        {
            Guid context = Guid.Empty;
            Marshal.ThrowExceptionForHR(Endpoint().SetMute(mute, ref context));
        }
    }

    public static class Keys
    {
        [DllImport("user32.dll")]
        static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);

        const uint ExtendedKey = 0x1;
        const uint KeyUp = 0x2;

        public static void Press(byte key)
        {
            keybd_event(key, 0, ExtendedKey, UIntPtr.Zero);
            keybd_event(key, 0, ExtendedKey | KeyUp, UIntPtr.Zero);
        }
    }
}
'@

$MediaKeys = @{
    play_pause = 0xB3
    next       = 0xB0
    previous   = 0xB1
    stop       = 0xB2
}

function Get-Audio {
    Import-Native $AudioSource
    [ordered]@{ volume = [Deskmate.Audio]::GetVolume(); muted = [Deskmate.Audio]::GetMute() }
}

# $A.level:  new volume 0-100, or $null
# $A.change: amount to add (negative = quieter), used when level is $null
# Turning the volume up also unmutes, which is what people expect.
function Set-Volume($A) {
    Import-Native $AudioSource
    $relative = $null -eq $A.level
    $target = if ($relative) { [Deskmate.Audio]::GetVolume() + [int]$A.change } else { [int]$A.level }
    $target = Limit-Percent $target
    [Deskmate.Audio]::SetVolume($target)
    $raising = if ($relative) { [int]$A.change -gt 0 } else { $target -gt 0 }
    if ($raising -and [Deskmate.Audio]::GetMute()) { [Deskmate.Audio]::SetMute($false) }
    Get-Audio
}

# $A.muted: $true or $false
function Set-Mute($A) {
    Import-Native $AudioSource
    [Deskmate.Audio]::SetMute([bool]$A.muted)
    Get-Audio
}

# $A.action: play_pause | next | previous | stop
function Send-MediaKey($A) {
    $key = $MediaKeys[[string]$A.action]
    if ($null -eq $key) { throw "Unknown media action '$($A.action)'." }
    Import-Native $AudioSource
    [Deskmate.Keys]::Press([byte]$key)
    @{ sent = $A.action }
}
