param()

$ErrorActionPreference = "Stop"
$PackageName = "44133SpikeChunsoftCo.Ltd.ZeroEscapeTheNonaryGames"
$Japanese = "ja-JP"

function Get-CurrentLocale {
    return (Get-ItemProperty "HKCU:\Control Panel\International").LocaleName
}

$original = Get-CurrentLocale
Write-Host "当前区域格式：$original"

$pkg = Get-AppxPackage -Name $PackageName -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $pkg) { throw "未找到已安装的 Zero Escape: The Nonary Games" }

try {
    Set-Culture -CultureInfo $Japanese
    Write-Host "已临时切换到 ja-JP，启动游戏……"
    Start-Process "explorer.exe" -ArgumentList "shell:AppsFolder\$($pkg.PackageFamilyName)!Game"

    $deadline = (Get-Date).AddMinutes(5)
    while ((Get-Date) -lt $deadline -and -not (Get-Process -Name skp1gp -ErrorAction SilentlyContinue)) {
        Start-Sleep -Milliseconds 500
    }
    if (Get-Process -Name skp1gp -ErrorAction SilentlyContinue) {
        Write-Host "游戏已启动，退出后会自动还原区域格式。"
        Wait-Process -Name skp1gp -ErrorAction SilentlyContinue
    } else {
        Write-Host "5 分钟内未检测到游戏进程，直接还原区域格式。"
    }
} finally {
    Set-Culture -CultureInfo $original
    Write-Host "已还原区域格式：$original"
}
