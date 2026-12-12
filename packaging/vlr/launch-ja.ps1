param()

$ErrorActionPreference = "Stop"
$PackageName = "44133SpikeChunsoftCo.Ltd.ZeroEscapeTheNonaryGames"
$Japanese = "ja-JP"
$GameProcesses = @("skp1gp", "skp2gp", "VLR")
$LauncherProcesses = @("Launcher", "GameLaunchHelper")

function Get-CurrentLocale {
    return (Get-ItemProperty "HKCU:\Control Panel\International").LocaleName
}

function Get-GameProcesses {
    return @(Get-Process -Name $GameProcesses -ErrorAction SilentlyContinue)
}

$original = Get-CurrentLocale
Write-Host "当前区域格式：$original"

$pkg = Get-AppxPackage -Name $PackageName -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $pkg) { throw "未找到已安装的 Zero Escape: The Nonary Games" }

$running = @(Get-Process -Name ($GameProcesses + $LauncherProcesses) -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    throw "检测到游戏或启动器已在运行（$($running.Name -join ', ')）。请先完全退出，再运行本脚本，否则语言判定可能仍使用旧的区域格式。"
}

try {
    Set-Culture -CultureInfo $Japanese
    Write-Host "已临时切换到 ja-JP，启动游戏……"
    Start-Process "explorer.exe" -ArgumentList "shell:AppsFolder\$($pkg.PackageFamilyName)!Game"

    # 启动器需要手动点击“起動”。只要启动器还开着，就继续等游戏进程；
    # 启动器关闭且没有游戏进程时才还原区域格式。
    $deadline = (Get-Date).AddMinutes(15)
    $started = $false
    while ((Get-Date) -lt $deadline) {
        if (Get-GameProcesses) { $started = $true; break }
        $launcher = Get-Process -Name $LauncherProcesses -ErrorAction SilentlyContinue
        if (-not $launcher) {
            Start-Sleep -Seconds 5
            if (Get-GameProcesses) { $started = $true }
            break
        }
        Start-Sleep -Seconds 1
    }

    if ($started) {
        Write-Host "游戏已启动，退出后会自动还原区域格式。"
        while (Get-GameProcesses) {
            Start-Sleep -Seconds 1
        }
    } else {
        Write-Host "未检测到游戏进程（启动器已关闭或等待超时），直接还原区域格式。"
    }
} finally {
    Set-Culture -CultureInfo $original
    Write-Host "已还原区域格式：$original"
}
