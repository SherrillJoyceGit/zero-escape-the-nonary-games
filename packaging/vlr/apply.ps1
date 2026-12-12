param(
    [string]$TargetPath = "",
    [string]$PatchPath = (Join-Path $PSScriptRoot "patch.bin"),
    [switch]$Restore
)

$ErrorActionPreference = "Stop"
$PackageName = "44133SpikeChunsoftCo.Ltd.ZeroEscapeTheNonaryGames"
$ArchiveName = "ze2_data_jp.bin"
$BackupSuffix = ".original.bak"

function Get-Sha256([string]$Path) {
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
}

function Find-GameArchive {
    $pkg = Get-AppxPackage -Name $PackageName -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $pkg) { throw "未找到已安装的 Zero Escape: The Nonary Games（Xbox App 版）" }
    # Xbox App 的 "XboxGames" 安装目录通常可写；包 InstallLocation 可能在
    # C:\Program Files\WindowsApps 下，只适合读取。
    foreach ($drive in [IO.DriveInfo]::GetDrives()) {
        if ($drive.DriveType -ne [IO.DriveType]::Fixed) { continue }
        $candidate = Join-Path $drive.RootDirectory.FullName (Join-Path "XboxGames" (Join-Path "Zero Escape- The Nonary Games" (Join-Path "Content" $ArchiveName)))
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    $candidates = @(
        (Join-Path $pkg.InstallLocation $ArchiveName),
        (Join-Path $pkg.InstallLocation (Join-Path "Content" $ArchiveName))
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    throw "找不到游戏数据：$($candidates -join ' 或 ')"
}

if (-not $TargetPath) {
    $TargetPath = Find-GameArchive
}
if (-not (Test-Path -LiteralPath $TargetPath)) {
    throw "目标文件不存在：$TargetPath"
}

$backup = "$TargetPath$BackupSuffix"

if ($Restore) {
    if (-not (Test-Path -LiteralPath $backup)) { throw "备份不存在：$backup" }
    Copy-Item -LiteralPath $backup -Destination $TargetPath -Force
    Write-Host ("已还原：" + (Get-Sha256 $TargetPath))
    exit 0
}

$running = Get-Process -Name skp1gp,skp2gp,Launcher,GameLaunchHelper,VLR -ErrorAction SilentlyContinue
if ($running) {
    throw "游戏正在运行，请先完全退出游戏"
}

$stream = [IO.File]::OpenRead($PatchPath)
$reader = New-Object IO.BinaryReader($stream)
try {
    $magic = [Text.Encoding]::ASCII.GetString($reader.ReadBytes(8))
    if ($magic -ne "ZEPATCH1") { throw "补丁文件格式不正确" }
    $sourceHash = ([BitConverter]::ToString($reader.ReadBytes(32))).Replace("-", "").ToLowerInvariant()
    $targetHash = ([BitConverter]::ToString($reader.ReadBytes(32))).Replace("-", "").ToLowerInvariant()
    $targetSize = [long]$reader.ReadUInt64()
    $null = $reader.ReadUInt32()
    $count = $reader.ReadUInt32()

    $currentHash = Get-Sha256 $TargetPath
    if ($currentHash -ne $sourceHash) {
        throw "游戏数据版本不匹配。`n预期：$sourceHash`n实际：$currentHash`n本补丁只适用于 Xbox 1.1.0.0 原版 ze2_data_jp.bin。"
    }

    if (Test-Path -LiteralPath $backup) {
        if ((Get-Sha256 $backup) -ne $sourceHash) { throw "已有备份指纹不符：$backup" }
    } else {
        Copy-Item -LiteralPath $TargetPath -Destination $backup
        if ((Get-Sha256 $backup) -ne $sourceHash) { throw "备份校验失败" }
    }

    try {
        $out = [IO.File]::Open($TargetPath, [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite)
        try {
            for ($i = 0; $i -lt $count; $i++) {
                $offset = [long]$reader.ReadUInt64()
                $length = [int]$reader.ReadUInt32()
                $data = $reader.ReadBytes($length)
                if ($data.Length -ne $length) { throw "补丁数据不完整" }
                $null = $out.Seek($offset, [IO.SeekOrigin]::Begin)
                $out.Write($data, 0, $data.Length)
            }
            $out.SetLength($targetSize)
            $out.Flush($true)
        } finally {
            $out.Close()
        }
        $resultHash = Get-Sha256 $TargetPath
        if ($resultHash -ne $targetHash) {
            throw "应用后指纹不符：$resultHash"
        }
    } catch {
        Copy-Item -LiteralPath $backup -Destination $TargetPath -Force
        throw "补丁应用失败，已还原原文件。$($_.Exception.Message)"
    }

    Write-Host "补丁应用成功。"
    Write-Host ("目标文件：" + $TargetPath)
    Write-Host ("SHA-256：" + $resultHash)
    Write-Host ("备份文件：" + $backup)
} finally {
    $reader.Close()
    $stream.Close()
}
