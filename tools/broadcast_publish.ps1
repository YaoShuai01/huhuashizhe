# 一键播报发布工具（零配置：自动读本机 admin.key）
# 由 tools/发布播报.bat 启动；也可右键"使用 PowerShell 运行"
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$server = 'http://121.199.75.235:8080'
$cfgPath = Join-Path $env:USERPROFILE '.huhuashizhe-schedule\config.properties'

function Get-AdminKey {
    if (-not (Test-Path $cfgPath)) { return $null }
    $line = Select-String -Path $cfgPath -Pattern '^admin.key=' | Select-Object -First 1
    if (-not $line) { return $null }
    $key = $line.Line.Split('=')[1].Trim()
    if ($key.Length -eq 0) { return $null }
    return $key
}

function Get-CurrentText {
    try {
        $r = Invoke-WebRequest -Uri "$server/app/broadcast.json?t=$(Get-Random)" -UseBasicParsing -TimeoutSec 10
        $json = [System.Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray()) | ConvertFrom-Json
        return $json.text
    } catch { return '' }
}

function Publish-Text([string]$text) {
    $key = Get-AdminKey
    if (-not $key) { throw "本机未找到 admin.key（$cfgPath）" }
    $authBody = [System.Text.Encoding]::UTF8.GetBytes(('{"key":"' + $key + '"}'))
    $auth = Invoke-RestMethod -Method Post -Uri "$server/schedule/auth" -ContentType 'application/json' -Body $authBody -TimeoutSec 15
    if ($auth.role -ne 'admin') { throw '该密钥不是管理员密钥' }
    $body = [System.Text.Encoding]::UTF8.GetBytes(('{"text":"' + ($text -replace '\\', '\\\\' -replace '"', '\"') + '"}'))
    $resp = Invoke-RestMethod -Method Post -Uri "$server/schedule/admin/broadcast" -ContentType 'application/json; charset=utf-8' -Headers @{ Authorization = "Bearer $($auth.token)" } -Body $body -TimeoutSec 15
    return $resp
}

$form = New-Object System.Windows.Forms.Form
$form.Text = '一键播报发布'
$form.Size = New-Object System.Drawing.Size(560, 400)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedSingle'
$form.MaximizeBox = $false

$tip = New-Object System.Windows.Forms.Label
$tip.Text = "写好文本点发布，手机端（快速遥控/快速识别页的喇叭按钮）10秒内生效，无需发版"
$tip.Location = New-Object System.Drawing.Point(14, 10)
$tip.Size = New-Object System.Drawing.Size(520, 20)
$tip.ForeColor = [System.Drawing.Color]::Gray
$form.Controls.Add($tip)

$box = New-Object System.Windows.Forms.TextBox
$box.Multiline = $true
$box.ScrollBars = 'Vertical'
$box.Font = New-Object System.Drawing.Font('Microsoft YaHei', 12)
$box.Location = New-Object System.Drawing.Point(14, 36)
$box.Size = New-Object System.Drawing.Size(520, 220)
$form.Controls.Add($box)

$btn = New-Object System.Windows.Forms.Button
$btn.Text = '发布播报'
$btn.Font = New-Object System.Drawing.Font('Microsoft YaHei', 11, [System.Drawing.FontStyle]::Bold)
$btn.Location = New-Object System.Drawing.Point(14, 268)
$btn.Size = New-Object System.Drawing.Size(400, 40)
$form.Controls.Add($btn)

$btnSay = New-Object System.Windows.Forms.Button
$btnSay.Text = '本机试听'
$btnSay.Location = New-Object System.Drawing.Point(428, 268)
$btnSay.Size = New-Object System.Drawing.Size(106, 40)
$form.Controls.Add($btnSay)

$status = New-Object System.Windows.Forms.Label
$status.Text = ''
$status.Location = New-Object System.Drawing.Point(14, 318)
$status.Size = New-Object System.Drawing.Size(520, 40)
$form.Controls.Add($status)

# 打开时预填服务器当前文本
$current = Get-CurrentText
if ($current) { $box.Text = $current }

$btn.Add_Click({
    $text = $box.Text.Trim()
    if (-not $text) { $status.Text = '播报文本不能为空'; $status.ForeColor = [System.Drawing.Color]::Firebrick; return }
    if ($text.Length -gt 500) { $status.Text = '超过500字，请精简'; $status.ForeColor = [System.Drawing.Color]::Firebrick; return }
    $btn.Enabled = $false
    $status.Text = '发布中...'
    $status.ForeColor = [System.Drawing.Color]::Gray
    $form.Refresh()
    try {
        $r = Publish-Text $text
        $status.Text = "发布成功！手机端10秒内生效：$($r.text)"
        $status.ForeColor = [System.Drawing.Color]::ForestGreen
    } catch {
        $status.Text = "发布失败：$($_.Exception.Message)"
        $status.ForeColor = [System.Drawing.Color]::Firebrick
    } finally {
        $btn.Enabled = $true
    }
})

$btnSay.Add_Click({
    $text = $box.Text.Trim()
    if (-not $text) { return }
    try {
        Add-Type -AssemblyName System.Speech
        $speak = New-Object System.Speech.Synthesis.SpeechSynthesizer
        $speak.SpeakAsyncCancelAll()
        $null = $speak.SpeakAsync($text)
    } catch { }
})

$form.Add_Shown({ $box.Focus() })
[void]$form.ShowDialog()
