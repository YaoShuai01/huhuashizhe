<#
  护花使者 一键发版（构建 -> 发布 -> 官网/镜像 -> 文档 -> 推送 -> 清理）
  ------------------------------------------------------------------
  前置条件（脚本会校验）：
    1. 已把 lib/core/constants/app_version.dart 与 pubspec.yaml 改成同一版本号 x.y.z+n；
    2. 已在 mine_sub_pages.dart 写好更新日志；
    3. 本机有 flutter / python(qrcode) / curl / ssh / scp，且 SSH 私钥可登录服务器。

  在项目根目录执行：

      powershell -ExecutionPolicy Bypass -File .\tools\release.ps1 `
        -Notes "本次更新说明（原样显示在 App 更新弹窗）" `
        -HistoryNote "版本历史表里这一行描述" `
        -AdminKey "***"

  常用参数：
      -SkipBuild     复用根目录已有的 护花使者_vX.Y.Z.apk，不重新构建
      -SkipTests     构建前不跑 flutter test
      -SkipPortal    不改官网门户、不重生成二维码、不推 portal 仓库
      -SkipDocs      不改两份文档基线
      -SkipCleanup   保留临时目录（排查用）
      -CleanWork     发版前清空常驻构建目录 D:\hhsz_release_work（默认保留以加速下次构建）
      -OnlyDocs      只按当前版本号更新两份文档基线，其余全部跳过（写错文档时修复用）

  构建说明：使用常驻目录 D:\hhsz_release_work 做增量构建（保留 .dart_tool/build/Gradle 缓存），
  只同步改动文件；已从仓库删除的源码不会自动从该目录清除，如遇异常构建用 -CleanWork 全量重建。

  说明：整条链路一次跑完，只在失败时抛错，避免逐步确认的往返。
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Notes,
    [string]$Version = '',
    [string]$AdminKey = '',
    [string]$ServerBaseUrl = 'http://121.199.75.235:8080',
    [string]$SshHost = '121.199.75.235',
    [string]$SshUser = 'Administrator',
    [string]$SshKey = "$env:USERPROFILE\.ssh\opencode_ed25519",
    [string]$HistoryNote = '',
    [string]$CommitMessage = '',
    [switch]$SkipBuild,
    [switch]$SkipTests,
    [switch]$SkipPortal,
    [switch]$SkipDocs,
    [switch]$SkipCleanup,
    [switch]$CleanWork,
    [switch]$OnlyDocs
)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$inv = [Globalization.CultureInfo]::InvariantCulture
$repoRoot = Split-Path -Parent $PSScriptRoot
$portalDir = Join-Path $repoRoot 'portal'
# 官网文件路径放在脚本作用域：Update-PortalFiles 生成，后续镜像同步还要使用
$htmlPath = Join-Path $portalDir 'index.html'
$qrPath = Join-Path $portalDir 'assets\img\download-qr.png'
$workDir = 'D:\hhsz_release_work'
$stepNo = 0
$stopwatch = [Diagnostics.Stopwatch]::StartNew()

function Write-Step([string]$Text) {
    $script:stepNo++
    Write-Host ''
    Write-Host ("==> [{0}] {1}" -f $script:stepNo, $Text) -ForegroundColor Cyan
}

function Write-Ok([string]$Text) {
    Write-Host "    OK  $Text" -ForegroundColor Green
}

function Invoke-GitPush([string]$RepoPath) {
    for ($i = 1; $i -le 6; $i++) {
        git -C $RepoPath -c http.version=HTTP/1.1 -c http.postBuffer=524288000 push origin main
        if ($LASTEXITCODE -eq 0) { return $true }
        Write-Host "    推送失败，第 $i 次，20 秒后重试..." -ForegroundColor Yellow
        Start-Sleep -Seconds 20
    }
    return $false
}

function Get-NextPatch([string]$Ver) {
    $p = $Ver.Split('.')
    return "$($p[0]).$($p[1]).$([int]$p[2] + 1)"
}

function Update-Docs {
    Write-Step '更新两份文档的版本基线与示例'
    if (-not $HistoryNote) { throw '请用 -HistoryNote 提供版本历史表里的一行描述（-SkipDocs 可跳过）' }
    $nextPatch = Get-NextPatch $Version
    $today = Get-Date -Format 'yyyy-MM-dd'
    $docPaths = @(
        (Join-Path $repoRoot '项目交接文档.md'),
        (Join-Path $repoRoot '协作规范与冲突处理补充文档.md')
    )
    foreach ($docPath in $docPaths) {
        if (-not (Test-Path -LiteralPath $docPath)) { Write-Warning "缺少文档：$docPath"; continue }
        $text = [IO.File]::ReadAllText($docPath, [Text.Encoding]::UTF8)
        $origText = $text
        $baselineMatch = [regex]::Match($text, '当前基线：`(\d+\.\d+\.\d+)\+(\d+)`')
        if (-not $baselineMatch.Success) { Write-Warning "未找到基线：$docPath"; continue }
        $oldVer = $baselineMatch.Groups[1].Value
        $oldCode = [int]$baselineMatch.Groups[2].Value
        $oldNextPatch = Get-NextPatch $oldVer

        # 历史表：去掉旧的“（当前）”标记，在最后一行后插入新行（重复执行时不再插）
        if (-not $text.Contains("| v$Version（当前） |")) {
            $text = $text.Replace('（当前）', '')
            $rows = [regex]::Matches($text, '(?m)^\| v\d+\.\d+\.\d+ \|.*$')
            if ($rows.Count -gt 0) {
                $lastRow = $rows[$rows.Count - 1]
                $nl = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
                $newRow = "$nl| v$Version（当前） | $HistoryNote |"
                $text = $text.Insert($lastRow.Index + $lastRow.Length, $newRow)
            } else {
                Write-Warning "未找到版本历史表：$docPath"
            }
        }
        # 最后更新（只有交接文档有这一行）
        $text = [regex]::Replace($text, '(?m)^> \*\*最后更新\*\*：[^\r\n]*',
            "> **最后更新**：$today（发布 v$Version；版本基线 v$Version+$versionCode；发布渠道为阿里云自有服务器）")
        # 示例链（先长后短，避免互相覆盖）
        $text = $text.Replace("$oldVer+$oldCode → $oldVer+$($oldCode + 1)", "$Version+$versionCode → $Version+$($versionCode + 1)")
        $text = $text.Replace("$oldVer → $oldNextPatch", "$Version → $nextPatch")
        $text = $text.Replace("$oldVer→$oldNextPatch", "$Version→$nextPatch")
        $text = $text.Replace("$oldVer → 3.15.0", "$Version → 3.15.0")
        $text = $text.Replace("$oldVer→3.15.0", "$Version→3.15.0")
        $text = $text.Replace("$oldVer → 4.0.0", "$Version → 4.0.0")
        $text = $text.Replace("$oldVer→4.0.0", "$Version→4.0.0")
        # 基线 / 版本号 / APK 名 / 线上版本 / 发布示例
        $text = $text.Replace("$oldVer+$oldCode", "$Version+$versionCode")
        $text = $text.Replace("version=$oldVer&versionCode=$oldCode", "version=$Version&versionCode=$versionCode")
        $text = $text.Replace("appVersion = '$oldVer'", "appVersion = '$Version'")
        $text = $text.Replace("护花使者_v$oldVer.apk", "护花使者_v$Version.apk")
        $text = $text.Replace("线上版本 ``v$oldVer``", "线上版本 ``v$Version``")
        $text = $text.Replace("阿里云 v$oldVer（", "阿里云 v$Version（")
        # 版本相关的自由文本日期同步为发布当天（避免基线升级后括号内日期残留）
        $text = [regex]::Replace($text,
            '(线上版本 `v' + [regex]::Escape($Version) + '`（)\d{4}-\d{2}-\d{2}( 发布）)',
            '${1}' + $today + '${2}')
        $text = [regex]::Replace($text,
            '(阿里云 v' + [regex]::Escape($Version) + '（)\d{4}-\d{2}-\d{2}( 已推送并验证线上页面）)',
            '${1}' + $today + '${2}')
        $text = $text.Replace("小功能是 ``$oldNextPatch``", "小功能是 ``$nextPatch``")
        if ($text -ne $origText) {
            [IO.File]::WriteAllText($docPath, $text, (New-Object Text.UTF8Encoding($false)))
            Write-Ok "已更新 $([IO.Path]::GetFileName($docPath))：$oldVer+$oldCode -> $Version+$versionCode"
        } else {
            Write-Warning "$([IO.Path]::GetFileName($docPath)) 无需修改或未匹配到基线"
        }
    }
}

function Update-PortalFiles {
    Write-Step '准备官网文件（版本/sha/大小、二维码、单文件、一致性校验）'
    $html = [IO.File]::ReadAllText($htmlPath, [Text.Encoding]::UTF8)
    $oldVer = [regex]::Match($html, 'v(\d+\.\d+\.\d+)').Groups[1].Value
    $oldSha = [regex]::Match($html, 'SHA-256\s+([0-9a-f]{64})').Groups[1].Value
    $oldBytesMatch = [regex]::Match($html, '([\d,]+) 字节 · ([\d.]+) MiB')
    $mib = ([math]::Round($size / 1MB, 2)).ToString('0.00', $inv)
    $mb = ([math]::Round($size / 1MB, 1)).ToString('0.0', $inv)
    $bytesText = ('{0:N0}' -f $size)
    if ($oldVer) { $html = $html.Replace("v$oldVer", "v$Version") }
    if ($oldSha) { $html = $html.Replace($oldSha, $sha) }
    if ($oldBytesMatch.Success) {
        $oldBytes = $oldBytesMatch.Groups[1].Value
        $oldMiB = $oldBytesMatch.Groups[2].Value
        $html = $html.Replace("$oldBytes 字节 · $oldMiB MiB", "$bytesText 字节 · $mib MiB")
        $oldMb = ([math]::Round([double]$oldMiB, 1)).ToString('0.0', $inv)
        $html = $html.Replace("$oldMb MB", "$mb MB")
    } else {
        Write-Warning '门户中未找到「字节 · MiB」信息，跳过大小文案替换'
    }
    [IO.File]::WriteAllText($htmlPath, $html, (New-Object Text.UTF8Encoding($false)))
    Write-Ok "门户版本 v$oldVer -> v$Version，sha/大小已同步"

    $qrScript = Join-Path $env:TEMP 'hhsz_qr.py'
    $qrCode = @"
import qrcode
q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=2)
q.add_data(r'$apkUrl')
q.make(fit=True)
q.make_image(fill_color='black', back_color='white').convert('RGB').save(r'$qrPath')
"@
    [IO.File]::WriteAllText($qrScript, $qrCode, (New-Object Text.UTF8Encoding($false)))
    python $qrScript
    if ($LASTEXITCODE -ne 0) { throw '二维码生成失败（需要 python qrcode 包）' }
    Remove-Item -LiteralPath $qrScript -Force
    Write-Ok '二维码已按新下载地址重新生成'

    Push-Location $portalDir
    try {
        python tools\build_singlefile.py
        if ($LASTEXITCODE -ne 0) { throw 'build_singlefile.py 失败' }
        python tools\check_versions.py --apk $apkPath
        if ($LASTEXITCODE -ne 0) { throw 'check_versions.py 断言未通过' }
    } finally {
        Pop-Location
    }
    Write-Ok '官网文件已就绪（等待上传完成后推送）'
}

# ---------- 1. 版本号校验 ----------
Write-Step '校验版本号'
$versionFile = Join-Path $repoRoot 'lib\core\constants\app_version.dart'
$pubspecFile = Join-Path $repoRoot 'pubspec.yaml'
$dartVersion = [regex]::Match(
    [IO.File]::ReadAllText($versionFile, [Text.Encoding]::UTF8), "appVersion\s*=\s*'([^']+)'"
).Groups[1].Value
$pubMatch = [regex]::Match(
    [IO.File]::ReadAllText($pubspecFile, [Text.Encoding]::UTF8), '(?m)^version:\s*([\d.]+)\+(\d+)'
)
$pubVersion = $pubMatch.Groups[1].Value
$versionCode = [int]$pubMatch.Groups[2].Value
if (-not $Version) { $Version = $dartVersion }
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "版本号格式错误：$Version（应为 x.y.z）" }
if ($Version -ne $dartVersion -or $Version -ne $pubVersion) {
    throw "版本号不一致：参数=$Version，app_version.dart=$dartVersion，pubspec=$pubVersion。请先统一版本号。"
}
if ($versionCode -le 0) { throw 'pubspec.yaml 缺少构建号（version: x.y.z+n）' }
$apkName = "护花使者_v$Version.apk"
$apkPath = Join-Path $repoRoot $apkName
$apkUrl = "$ServerBaseUrl/app/huhuashizhe_v$Version.apk"
Write-Ok "v$Version+$versionCode -> $apkName"

if ($OnlyDocs) {
    Update-Docs
    Write-Host ''
    Write-Host '仅文档模式完成（未构建、未发布、未提交）' -ForegroundColor Green
    return
}

# ---------- 2. 构建（常驻目录增量） ----------
if (-not $SkipBuild) {
    if ($CleanWork -and (Test-Path -LiteralPath $workDir)) {
        Remove-Item -LiteralPath $workDir -Recurse -Force
    }
    $firstCopy = -not (Test-Path -LiteralPath $workDir)
    Write-Step ("增量构建 release APK（{0}）" -f ($(if ($firstCopy) { '首次全量复制' } else { '仅同步改动' })))
    New-Item -ItemType Directory -Force -Path $workDir | Out-Null
    $excludeDirs = @(
        'build', '.dart_tool', '.git', 'esp32_drone_espfc', 'esp32_vision', 'model_trainer',
        'server', 'portal', 'AI代理服务端部署包', '.uploads', '.docxbuild', '.preview',
        'ppt_work', '.trae-html-share-packages'
    ) | ForEach-Object { Join-Path $repoRoot $_ }
    $roboArgs = @($repoRoot, $workDir, '/E', '/XJ', '/XD') + $excludeDirs + @(
        '/XF', '*.apk', '*.bin', '*.log', '*.pptx', '*.docx', '/NFL', '/NDL', '/NJH', '/NJS', '/NP'
    )
    robocopy @roboArgs | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy 同步源码失败（exit=$LASTEXITCODE）" }

    Push-Location $workDir
    try {
        flutter pub get
        if ($LASTEXITCODE -ne 0) { throw 'flutter pub get 失败' }
        if (-not $SkipTests) {
            Write-Host '    flutter test ...' -ForegroundColor Yellow
            flutter test
            if ($LASTEXITCODE -ne 0) { throw 'flutter test 未全绿，已中止发版' }
        }
        Write-Host '    flutter build apk --release ...' -ForegroundColor Yellow
        flutter build apk --release
        if ($LASTEXITCODE -ne 0) { throw 'flutter build apk 失败' }
    } finally {
        Pop-Location
    }
    $builtApk = Join-Path $workDir 'build\app\outputs\flutter-apk\app-release.apk'
    if (-not (Test-Path -LiteralPath $builtApk)) { throw "未找到构建产物：$builtApk" }
    Copy-Item -LiteralPath $builtApk -Destination $apkPath -Force
    Write-Ok 'APK 已复制到项目根目录'
} else {
    Write-Step '跳过构建，使用已有 APK'
    if (-not (Test-Path -LiteralPath $apkPath)) { throw "未找到 $apkName（-SkipBuild 时需要已构建好的产物）" }
}

# ---------- 3. APK 校验 ----------
Write-Step '校验 APK（大小/sha256/包名/版本/签名）'
$size = (Get-Item -LiteralPath $apkPath).Length
$sha = (Get-FileHash -LiteralPath $apkPath -Algorithm SHA256).Hash.ToLower($inv)
$checkDir = 'C:\hhsz_check'
New-Item -ItemType Directory -Force -Path $checkDir | Out-Null
$checkApk = Join-Path $checkDir 'check.apk'
Copy-Item -LiteralPath $apkPath -Destination $checkApk -Force

$aapt = $null
$apksigner = $null
$sdkCandidates = @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT, (Join-Path $env:LOCALAPPDATA 'Android\Sdk')) |
    Where-Object { $_ -and (Test-Path -LiteralPath $_) }
foreach ($sdk in $sdkCandidates) {
    $btRoot = Join-Path $sdk 'build-tools'
    if (-not (Test-Path -LiteralPath $btRoot)) { continue }
    $bt = Get-ChildItem -LiteralPath $btRoot -Directory |
        Sort-Object { try { [version](($_.Name -split '-')[0]) } catch { [version]'0.0.0' } } |
        Select-Object -Last 1
    if ($bt) {
        $candidateAapt = Join-Path $bt.FullName 'aapt.exe'
        $candidateSigner = Join-Path $bt.FullName 'apksigner.bat'
        if (Test-Path -LiteralPath $candidateAapt) { $aapt = $candidateAapt }
        if (Test-Path -LiteralPath $candidateSigner) { $apksigner = $candidateSigner }
        break
    }
}
if ($aapt) {
    $badging = & $aapt dump badging $checkApk 2>$null
    $pkgLine = ($badging | Select-String '^package:' | Select-Object -First 1).Line
    $m = [regex]::Match($pkgLine, "name='([^']+)' versionCode='(\d+)' versionName='([^']+)'")
    if (-not $m.Success) { throw "aapt 解析失败：$pkgLine" }
    if ($m.Groups[1].Value -ne 'com.huhuashizhe.huhuashizhe') { throw "包名不符：$($m.Groups[1].Value)" }
    if ($m.Groups[3].Value -ne $Version) { throw "versionName 不符：$($m.Groups[3].Value) != $Version" }
    if ([int]$m.Groups[2].Value -ne $versionCode) { throw "versionCode 不符：$($m.Groups[2].Value) != $versionCode" }
    Write-Ok "包名/版本校验通过（$($m.Groups[1].Value) v$Version+$versionCode）"
} else {
    Write-Warning '未找到 aapt，跳过包名/版本校验'
}
if ($apksigner) {
    & $apksigner verify $checkApk | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'APK 签名校验失败' }
    Write-Ok '签名校验通过'
} else {
    Write-Warning '未找到 apksigner，跳过签名校验'
}
Write-Ok ("大小 {0:N0} 字节（{1:N1} MB）" -f $size, ($size / 1MB))
Write-Ok "sha256 $sha"

# ---------- 4. 上传 APK 与官网准备并行 ----------
if (-not $AdminKey) {
    throw '请用 -AdminKey 传入管理员密钥（脚本非交互，不会提示输入）'
}
Write-Step '后台上传 APK'
$publishScript = Join-Path $PSScriptRoot 'publish-update.ps1'
$uploadJob = Start-Job -ScriptBlock {
    param($publishPs1, $apk, $notes, $ver, $base, $key)
    & $publishPs1 -Apk $apk -Notes $notes -Version $ver -ServerBaseUrl $base -AdminKey $key
} -ArgumentList $publishScript, $apkPath, $Notes, $Version, $ServerBaseUrl, $AdminKey
Write-Ok '上传已开始（后台进行）'

if (-not $SkipPortal) {
    try {
        Update-PortalFiles
    } catch {
        Stop-Job $uploadJob -ErrorAction SilentlyContinue
        Remove-Job $uploadJob -Force -ErrorAction SilentlyContinue
        throw
    }
}

Write-Step '等待 APK 上传完成'
if (-not (Wait-Job $uploadJob -Timeout 1800)) {
    Stop-Job $uploadJob -ErrorAction SilentlyContinue
    Remove-Job $uploadJob -Force -ErrorAction SilentlyContinue
    throw 'APK 上传超时（30 分钟）'
}
$uploadState = $uploadJob.State
$uploadLog = Receive-Job $uploadJob
Remove-Job $uploadJob -Force -ErrorAction SilentlyContinue
if ($uploadState -ne 'Completed') {
    $uploadLog | Select-Object -Last 20 | Write-Host
    throw 'APK 上传失败'
}
$uploadLog | Select-Object -Last 5 | ForEach-Object { Write-Host "    $_" }
Write-Ok 'APK 已上传'

# ---------- 5. 线上验证 ----------
Write-Step '线上验证（版本/HEAD/Range）'
$online = Invoke-RestMethod -Uri "$ServerBaseUrl/schedule/version" -TimeoutSec 30
if ($online.versionName -ne $Version -or [int]$online.versionCode -ne $versionCode) {
    throw "线上版本不符：$($online.versionName)+$($online.versionCode)"
}
$headText = (curl.exe -sI --max-time 30 $apkUrl | Out-String)
$onlineLen = [regex]::Match($headText, 'Content-Length:\s*(\d+)').Groups[1].Value
if (-not $onlineLen) { throw 'HEAD 未返回 Content-Length' }
if ([long]$onlineLen -ne $size) { throw "线上大小不符：$onlineLen != $size" }
$rangeText = (curl.exe -s -o NUL -D - --max-time 60 -H 'Range: bytes=0-1023' $apkUrl | Out-String)
if ($rangeText -notmatch '206') { throw 'Range 请求未返回 206' }
Write-Ok '线上版本、大小、断点续传均正常'

# ---------- 6. 官网门户 + 二维码 + 镜像 ----------
if (-not $SkipPortal) {
    Write-Step '提交并推送门户仓库'
    git -C $portalDir add -A
    git -C $portalDir commit -m "update: 下载版本更新至 v$Version" | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Warning '门户无新变更可提交（可能重复执行）' }
    if (-not (Invoke-GitPush $portalDir)) { throw '门户仓库推送失败（已重试 6 次）' }
    Write-Ok '门户仓库已推送'

    Write-Step '等待 GitHub Pages 生效'
    $pagesOk = $false
    $portalHead = (git -C $portalDir rev-parse HEAD).Trim()
    for ($i = 1; $i -le 8; $i++) {
        $cacheBuster = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        $pagesUrl = "https://yaoshuai01.github.io/huhuashizhe-portal/?cb=$cacheBuster"
        $pagesHtml = (curl.exe -fsSL --max-time 20 -H 'Cache-Control: no-cache' $pagesUrl | Out-String)
        if ($LASTEXITCODE -eq 0 -and
            $pagesHtml -match [regex]::Escape("v$Version") -and
            $pagesHtml -match $sha.Substring(0, 8)) {
            $pagesOk = $true
            break
        }
        Start-Sleep -Seconds 10
    }
    if (-not $pagesOk) {
        # 本机访问 github.io 经常超时；若 GitHub 侧最新 Pages 构建已完成且提交一致，按成功继续，避免阻断镜像/文档/主仓库提交。
        $latestBuild = gh api repos/YaoShuai01/huhuashizhe-portal/pages/builds/latest | ConvertFrom-Json
        if ($latestBuild.status -eq 'built' -and $latestBuild.commit -eq $portalHead) {
            Write-Warning 'Pages 页面本机轮询超时；GitHub 构建状态已 built 且提交一致，继续后续步骤'
        } else {
            throw "GitHub Pages 未生效，且最新构建状态不匹配：status=$($latestBuild.status), commit=$($latestBuild.commit), expected=$portalHead"
        }
    } else {
        Write-Ok 'GitHub Pages 已生效'
    }

    Write-Step '同步服务器镜像 /site/'
    if (-not (Test-Path -LiteralPath $SshKey)) { throw "找不到 SSH 私钥：$SshKey" }
    $stage = 'C:\hhsz_site_upload'
    New-Item -ItemType Directory -Force -Path (Join-Path $stage 'assets\img') | Out-Null
    Copy-Item -LiteralPath $htmlPath -Destination (Join-Path $stage 'index.html') -Force
    Copy-Item -LiteralPath $qrPath -Destination (Join-Path $stage 'assets\img\download-qr.png') -Force
    $siteRoot = 'C:/huhuashizhe/tomcat/webapps/ROOT/site'
    scp -i $SshKey -o StrictHostKeyChecking=no (Join-Path $stage 'index.html') "${SshUser}@${SshHost}:$siteRoot/index.html"
    if ($LASTEXITCODE -ne 0) { throw '镜像 index.html 上传失败' }
    scp -i $SshKey -o StrictHostKeyChecking=no (Join-Path $stage 'assets\img\download-qr.png') "${SshUser}@${SshHost}:$siteRoot/assets/img/download-qr.png"
    if ($LASTEXITCODE -ne 0) { throw '镜像二维码上传失败' }
    $mirrorHtml = (Invoke-WebRequest -Uri "$ServerBaseUrl/site/" -UseBasicParsing -TimeoutSec 30).Content
    if ($mirrorHtml -notmatch [regex]::Escape("v$Version")) { throw '镜像页面未更新到新版本' }
    Write-Ok '服务器镜像已同步并可访问'
}

# ---------- 7. 文档基线 ----------
if (-not $SkipDocs) {
    Update-Docs
}

# ---------- 8. 提交主仓库 ----------
Write-Step '提交并推送主仓库'
if (-not $CommitMessage) { $CommitMessage = "v${Version}: 发版" }
$tracked = @(
    'lib/core/constants/app_version.dart',
    'lib/features/mine/pages/mine_sub_pages.dart',
    'pubspec.yaml',
    '项目交接文档.md',
    '协作规范与冲突处理补充文档.md',
    'portal',
    'tools/release.ps1'
)
git -C $repoRoot add -- $tracked
git -C $repoRoot commit -m $CommitMessage | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Warning '主仓库无待提交变更' }
if (-not (Invoke-GitPush $repoRoot)) { throw '主仓库推送失败（已重试 6 次）' }
Write-Ok '主仓库已推送'

# ---------- 9. 清理 ----------
if (-not $SkipCleanup) {
    Write-Step '清理临时目录'
    $cleanup = @('C:\hhsz_check', 'C:\hhsz_site_upload')
    if ($CleanWork) { $cleanup = @($workDir) + $cleanup }
    foreach ($path in $cleanup) {
        if ([string]::IsNullOrWhiteSpace($path)) { continue }
        $full = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($path))
        if ($full -eq [IO.Path]::GetPathRoot($full)) { throw "拒绝删除根目录：$full" }
        if (Test-Path -LiteralPath $full) {
            Remove-Item -LiteralPath $full -Recurse -Force
            Write-Ok "已删除 $full"
        }
    }
}

$stopwatch.Stop()
Write-Host ''
Write-Host ('发版完成：v{0}+{1}  耗时 {2:N1} 分钟' -f $Version, $versionCode, $stopwatch.Elapsed.TotalMinutes) -ForegroundColor Green
Write-Host "APK：$apkPath（$('{0:N0}' -f $size) 字节）"
Write-Host "sha256：$sha"
Write-Host "下载：$apkUrl"
Write-Host "官网：https://yaoshuai01.github.io/huhuashizhe-portal/"
Write-Host "镜像：$ServerBaseUrl/site/"
