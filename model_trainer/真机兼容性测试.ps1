# 真机兼容性测试：抓取 App 启动推理引擎时的后端选择与单帧耗时
#
# 用法：双击同目录的「启动真机测试.bat」，或
#   powershell -ExecutionPolicy Bypass -File 真机兼容性测试.ps1
#
# 依赖：手机开 USB 调试并插线；adb 取 Android SDK platform-tools 下的那份。

$ErrorActionPreference = "Stop"

# ---- 定位 adb ----
$adbCandidates = @(
    "$env:LOCALAPPDATA\Android\sdk\platform-tools\adb.exe",
    "D:\Android\sdk\platform-tools\adb.exe"
)
$adb = $adbCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $adb) {
    $cmd = Get-Command adb -ErrorAction SilentlyContinue
    if ($cmd) { $adb = $cmd.Source } else {
        Write-Host "找不到 adb。请在 Android SDK 的 platform-tools 目录下运行，或把 adb 加进 PATH。" -ForegroundColor Red
        exit 1
    }
}

# ---- 检查设备 ----
$devices = & $adb devices | Select-Object -Skip 1 | Where-Object { $_ -match "\sdevice$" }
if (-not $devices) {
    Write-Host "没有检测到设备。请插上数据线、开启 USB 调试，并允许本机调试授权。" -ForegroundColor Red
    & $adb devices
    exit 1
}

$model = (& $adb shell getprop ro.product.model).Trim()
$sdk = (& $adb shell getprop ro.build.version.sdk).Trim()
$abi = (& $adb shell getprop ro.product.cpu.abi).Trim()

$outDir = Join-Path $PSScriptRoot "runs\convert_exp"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$log = Join-Path $outDir "device_compat_$stamp.log"

$head = @(
    "设备型号: $model",
    "Android API: $sdk",
    "ABI: $abi",
    "采集时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')",
    ""
)
$head | Out-File -FilePath $log -Encoding utf8
$head | ForEach-Object { Write-Host $_ -ForegroundColor Cyan }

Write-Host "请在手机上打开 App →「模型测试」页 → 打开摄像头开关。" -ForegroundColor Yellow
Write-Host "日志实时写入: $log" -ForegroundColor Yellow
Write-Host "按 Ctrl+C 结束采集。" -ForegroundColor Yellow
Write-Host ""

& $adb logcat -c
& $adb logcat -s flutter | Select-String -Pattern "\[Inference\]" | ForEach-Object {
    Write-Host $_.Line
    $_.Line | Out-File -FilePath $log -Append -Encoding utf8
}
