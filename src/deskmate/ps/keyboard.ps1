# Keyboard languages.
#
# The installed list is the one in Settings > Time & language > Language
# (Get-/Set-WinUserLanguageList). Switching sends the same request to the
# focused window that Win+Space does: WM_INPUTLANGCHANGEREQUEST.

$KeyboardSource = @'
using System;
using System.Runtime.InteropServices;

namespace Deskmate
{
    public static class Layout
    {
        [DllImport("user32.dll")]
        static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")]
        static extern uint GetWindowThreadProcessId(IntPtr window, IntPtr process);
        [DllImport("user32.dll")]
        static extern IntPtr GetKeyboardLayout(uint thread);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern IntPtr LoadKeyboardLayout(string id, uint flags);
        [DllImport("user32.dll")]
        static extern bool PostMessage(IntPtr window, uint message, IntPtr wParam, IntPtr lParam);

        const uint Activate = 0x1;                // KLF_ACTIVATE
        const uint InputLangChangeRequest = 0x50; // WM_INPUTLANGCHANGEREQUEST

        // Language id (low word of the HKL) of the layout in the focused window.
        public static int Current()
        {
            uint thread = GetWindowThreadProcessId(GetForegroundWindow(), IntPtr.Zero);
            return (int)((long)GetKeyboardLayout(thread) & 0xFFFF);
        }

        // layoutId: 8 hex digits, e.g. "00000409" for US English.
        public static bool Switch(string layoutId)
        {
            IntPtr layout = LoadKeyboardLayout(layoutId, Activate);
            if (layout == IntPtr.Zero) return false;
            return PostMessage(GetForegroundWindow(), InputLangChangeRequest, IntPtr.Zero, layout);
        }
    }
}
'@

# Input method tips look like "0409:00000409" (language id : keyboard layout id).
# IMEs (Chinese, Japanese, ...) use a GUID pair instead of a layout id.
function Get-LayoutId([string]$Tip) {
    $lang, $layout = $Tip -split ':', 2
    if ($layout -match '^[0-9A-Fa-f]{8}$') { return $layout }
    return $lang.PadLeft(8, '0')
}

function Get-KeyboardLanguages {
    Import-Native $KeyboardSource
    $current = '{0:X4}' -f [Deskmate.Layout]::Current()
    $languages = @((Get-WinUserLanguageList) | ForEach-Object {
        $tips = @($_.InputMethodTips)
        [ordered]@{
            tag     = $_.LanguageTag
            name    = $_.LocalizedName
            english = $_.EnglishName
            active  = [bool]($tips | Where-Object { $_ -like "${current}:*" })
        }
    })
    @{ languages = $languages }
}

function New-LanguageResult([bool]$Changed, [string]$Message) {
    [ordered]@{ changed = $Changed; message = $Message; languages = (Get-KeyboardLanguages).languages }
}

# Finds an installed language by tag ("en-US"), tag prefix ("en") or name ("English").
function Find-Language($List, [string]$Query) {
    $match = $List | Where-Object { $_.LanguageTag -eq $Query } | Select-Object -First 1
    if (-not $match) { $match = $List | Where-Object { $_.LanguageTag -like "$Query-*" } | Select-Object -First 1 }
    if (-not $match) {
        $pattern = '*' + [WildcardPattern]::Escape($Query) + '*'
        $match = $List | Where-Object { $_.EnglishName -like $pattern -or $_.LocalizedName -like $pattern } |
            Select-Object -First 1
    }
    $match
}

# $A.tag: BCP 47 language tag, e.g. "en-US"
function Add-KeyboardLanguage($A) {
    $list = Get-WinUserLanguageList
    $existing = $list | Where-Object { $_.LanguageTag -eq $A.tag } | Select-Object -First 1
    if ($existing) {
        return New-LanguageResult $false "$($existing.LanguageTag) is already installed."
    }
    $list.Add([string]$A.tag)
    Set-WinUserLanguageList -LanguageList $list -Force
    New-LanguageResult $true "Added $($A.tag)."
}

# $A.tag: tag, prefix or name of an installed language
function Remove-KeyboardLanguage($A) {
    $list = Get-WinUserLanguageList
    $match = Find-Language $list ([string]$A.tag)
    if (-not $match) { throw "No installed keyboard language matches '$($A.tag)'." }
    if ($list.Count -le 1) { throw 'This is the only keyboard language; Windows needs at least one.' }
    $removed = $match.LanguageTag
    $list.Remove($match) | Out-Null
    Set-WinUserLanguageList -LanguageList $list -Force
    New-LanguageResult $true "Removed $removed."
}

# $A.tag: tag, prefix or name of an installed language
function Switch-KeyboardLanguage($A) {
    $match = Find-Language (Get-WinUserLanguageList) ([string]$A.tag)
    if (-not $match) { throw "No installed keyboard language matches '$($A.tag)'. Add it first." }
    $tip = @($match.InputMethodTips)[0]
    if (-not $tip) { throw "$($match.LanguageTag) has no keyboard layout." }
    Import-Native $KeyboardSource
    if (-not [Deskmate.Layout]::Switch((Get-LayoutId $tip))) {
        throw "Windows refused to switch to $($match.LanguageTag)."
    }
    @{ switched_to = $match.LanguageTag; name = $match.LocalizedName }
}
