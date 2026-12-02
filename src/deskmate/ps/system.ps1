# Apps, websites, theme, battery, screen lock, and the combined status.

$ThemeKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'

function Get-Battery {
    $battery = Get-CimInstance -ClassName Win32_Battery | Select-Object -First 1
    if (-not $battery) { return @{ present = $false } }
    # BatteryStatus 1, 4 and 5 mean the battery is discharging (normal, low, critical).
    [ordered]@{
        present    = $true
        percent    = [int]$battery.EstimatedChargeRemaining
        plugged_in = -not ($battery.BatteryStatus -in 1, 4, 5)
    }
}

function Get-Theme {
    $theme = Get-ItemProperty -Path $ThemeKey
    @{ dark_mode = ($theme.AppsUseLightTheme -eq 0) }
}

# $A.enabled: $true for dark mode, $false for light mode
function Set-DarkMode($A) {
    $light = [int](-not [bool]$A.enabled)
    Set-ItemProperty -Path $ThemeKey -Name AppsUseLightTheme -Value $light -Type DWord
    Set-ItemProperty -Path $ThemeKey -Name SystemUsesLightTheme -Value $light -Type DWord
    Get-Theme
}

# Every Start menu app, classic programs and Store apps alike.
# Python caches this list (it takes ~3 s) and picks the app to open.
function Get-Apps {
    $apps = @(Get-StartApps | ForEach-Object { [ordered]@{ name = $_.Name; id = $_.AppID } })
    @{ apps = $apps }
}

# $A.id: an AppID from Get-Apps
function Start-App($A) {
    Start-Process "shell:AppsFolder\$([string]$A.id)"
    @{ started = $A.id }
}

# $A.url:    an http or https address (Python checks this before calling)
# $A.screen: 'current' leaves the browser where it is; 'laptop' or 'external'
#            moves its window to that screen and maximizes it there
function Open-Url($A) {
    $url = [string]$A.url
    if ($url -notmatch '^https?://') { throw "Only http and https links can be opened, got '$url'." }
    Start-Process $url
    $screen = if ($A.screen) { [string]$A.screen } else { 'current' }
    if ($screen -ne 'current') { Move-BrowserToScreen $screen }
    [ordered]@{ opened = $url; screen = $screen }
}

function Lock-Screen {
    Start-Process -FilePath rundll32.exe -ArgumentList 'user32.dll,LockWorkStation'
    @{ locked = $true }
}

function Get-Status {
    # The leading comma keeps one-item lists as lists in the JSON.
    [ordered]@{
        screens   = Get-Part { , @((Get-ScreenList).screens) }
        displays  = Get-Part { , @((Get-Brightness).displays) }
        audio     = Get-Part { Get-Audio }
        battery   = Get-Part { Get-Battery }
        theme     = Get-Part { Get-Theme }
        keyboard  = Get-Part { , @((Get-KeyboardLanguages).languages) }
    }
}

# Loads every native helper without doing anything, to check that it all compiles.
function Test-Deskmate {
    foreach ($source in $DdcSource, $AudioSource, $KeyboardSource, $ScreensSource) { Import-Native $source }
    @{ ok = $true; powershell = $PSVersionTable.PSVersion.ToString() }
}
