param(
    [string]$Features = "build_features.json"
)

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

Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
& $python -m PyInstaller MyToolBox.spec --clean --noconfirm
