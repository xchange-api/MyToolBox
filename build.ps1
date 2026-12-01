param(
    [string]$Features = "build_features.json",
    [switch]$NoPause
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = "python"
}

# 构建功能清单：决定哪些插件会被打进 exe（默认不含 sguard_limiter）
if ([System.IO.Path]::IsPathRooted($Features)) {
    $featuresPath = $Features
} else {
    $featuresPath = Join-Path $PSScriptRoot $Features
}
if (-not (Test-Path $featuresPath)) {
    Write-Warning "找不到构建功能配置 $featuresPath，将使用默认配置"
}
$env:MYTOOLBOX_FEATURES = $featuresPath

$code = 0
$running = Get-Process MyToolBox -ErrorAction SilentlyContinue
if ($running) {
    Write-Warning "检测到 MyToolBox 正在运行，dist\MyToolBox.exe 被占用。"
    Write-Warning "请先从托盘退出（或在任务管理器结束 MyToolBox），再重新构建。"
    $code = 1
} else {
    Remove-Item -Recurse -Force build -ErrorAction SilentlyContinue
    # 只删除旧 exe，保留 dist 下的 config.json / mytoolbox.log
    Remove-Item -Force (Join-Path $PSScriptRoot "dist\MyToolBox.exe") -ErrorAction SilentlyContinue
    & $python -m PyInstaller (Join-Path $PSScriptRoot "MyToolBox.spec") --clean --noconfirm
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        Write-Host "PyInstaller 构建失败，退出码 $code" -ForegroundColor Red
    }
}

# 右键“使用 PowerShell 运行”时窗口会在结束时立刻关闭；只有父进程是
# explorer.exe 时才暂停，终端/自动化构建不受影响。
if (-not $NoPause) {
    $parentId = (Get-CimInstance Win32_Process -Filter "ProcessId=$PID").ParentProcessId
    $parent = Get-Process -Id $parentId -ErrorAction SilentlyContinue
    if ($parent -and $parent.ProcessName -eq "explorer") {
        Read-Host "按回车关闭窗口"
    }
}

exit $code
