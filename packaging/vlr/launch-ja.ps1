param()

$ErrorActionPreference = "Stop"
$PackageName = "44133SpikeChunsoftCo.Ltd.ZeroEscapeTheNonaryGames"
$Japanese = "ja-JP"
$GameProcessNames = @("skp1gp", "skp2gp", "VLR")
$LauncherProcessNames = @("Launcher", "GameLaunchHelper")
$WindowPattern = "ZERO ESCAPE|NONARY GAMES|善人シボウデス|Virtue"
$LauncherWaitSeconds = 60
$GameWaitMinutes = 15
$LauncherGoneGraceSeconds = 30

function Get-CurrentLocale {
    return (Get-ItemProperty "HKCU:\Control Panel\International").LocaleName
}

function Get-GameProcesses {
    $byName = @(Get-Process -Name $GameProcessNames -ErrorAction SilentlyContinue)
    if ($byName.Count -gt 0) { return $byName }
    # 进程名不匹配时，按安装目录兜底；排除启动器进程，避免把启动器当成游戏。
    if ($script:PackageRoot) {
        return @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
            $_.Path -and $_.Path.StartsWith($script:PackageRoot, [StringComparison]::OrdinalIgnoreCase) -and
            ($LauncherProcessNames -notcontains $_.Name)
        })
    }
    return @()
}

function Get-LauncherProcesses {
    $byName = @(Get-Process -Name $LauncherProcessNames -ErrorAction SilentlyContinue)
    if ($byName.Count -gt 0) { return $byName }
    return @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
        $_.MainWindowTitle -and $_.MainWindowTitle -match $WindowPattern
    })
}

$original = Get-CurrentLocale
Write-Host "当前区域格式：$original"

$pkg = Get-AppxPackage -Name $PackageName -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $pkg) { throw "未找到已安装的 Zero Escape: The Nonary Games" }
$script:PackageRoot = $pkg.InstallLocation

$running = @((Get-GameProcesses) + (Get-LauncherProcesses) | Where-Object { $_ -and $_.Name })
if ($running.Count -gt 0) {
    throw "检测到游戏或启动器已在运行（$($running.Name -join ', ')）。请先完全退出，再运行本脚本，否则语言判定可能仍使用旧的区域格式。"
}

try {
    Set-Culture -CultureInfo $Japanese
    Start-Sleep -Milliseconds 500
    $check = Get-CurrentLocale
    if ($check -ne $Japanese) {
        throw "区域格式切换失败：期望 $Japanese，实际 $check"
    }
    Write-Host "已临时切换到 ja-JP（校验通过），启动游戏……"
    Start-Process "explorer.exe" -ArgumentList "shell:AppsFolder\$($pkg.PackageFamilyName)!Game"

    $launcherSeenAt = $null
    $launcherGoneAt = $null
    $game = @()
    $startedAt = Get-Date
    while ($true) {
        $game = @(Get-GameProcesses)
        if ($game.Count -gt 0) { break }

        $launcher = @(Get-LauncherProcesses)
        if ($launcher.Count -gt 0) {
            if ($null -eq $launcherSeenAt) {
                $launcherSeenAt = Get-Date
                Write-Host "已检测到启动器，区域格式保持 ja-JP。请在启动器中点击「起動」并选择 VLR。"
            }
            $launcherGoneAt = $null
            if (((Get-Date) - $launcherSeenAt).TotalMinutes -ge $GameWaitMinutes) {
                Write-Host "启动器已打开 $GameWaitMinutes 分钟仍未检测到游戏进程，停止等待。"
                break
            }
            Start-Sleep -Seconds 1
            continue
        }

        if ($null -ne $launcherSeenAt) {
            if ($null -eq $launcherGoneAt) {
                $launcherGoneAt = Get-Date
                Write-Host "启动器已关闭，等待游戏进程启动（最多 $LauncherGoneGraceSeconds 秒）……"
            }
            if (((Get-Date) - $launcherGoneAt).TotalSeconds -ge $LauncherGoneGraceSeconds) {
                $game = @(Get-GameProcesses)
                if ($game.Count -gt 0) { break }
                Write-Host "启动器关闭后 $LauncherGoneGraceSeconds 秒内未检测到游戏进程，停止等待。"
                break
            }
        } elseif (((Get-Date) - $startedAt).TotalSeconds -ge $LauncherWaitSeconds) {
            Write-Host "$LauncherWaitSeconds 秒内未检测到启动器或游戏进程，停止等待。"
            break
        }
        Start-Sleep -Milliseconds 500
    }

    if ($game.Count -gt 0) {
        Write-Host "已检测到游戏进程，等待游戏退出……"
        while (@(Get-GameProcesses).Count -gt 0) {
            Start-Sleep -Seconds 1
        }
        Write-Host "游戏已退出。"
    }
} finally {
    Set-Culture -CultureInfo $original
    Write-Host "已还原区域格式：$original"
}
