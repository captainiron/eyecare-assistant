$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "未找到 .venv，请先创建虚拟环境并安装 requirements.txt。"
}

Write-Host "检查 PyInstaller..." -ForegroundColor Cyan
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $Python -m pip show pyinstaller *> $null
$hasPyInstaller = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prevEap
if (-not $hasPyInstaller) {
    & $Python -m pip install pyinstaller
}

$IconPath = Join-Path $Root "eyecare\assets\app_icon.ico"
$IconArgs = @()
if (Test-Path $IconPath) {
    $IconArgs = @("--icon", $IconPath)
}

Write-Host "正在打包独立 Windows 护眼助手 (.exe，含内嵌思源黑体)..." -ForegroundColor Cyan
& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onefile `
    --name "远眺护眼助手" `
    @IconArgs `
    --add-data "eyecare\assets\fonts;eyecare\assets\fonts" `
    --exclude-module PySide6.QtWebEngineCore `
    --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtWebEngineQuick `
    --exclude-module PySide6.QtPdf `
    --exclude-module PySide6.QtPdfWidgets `
    --exclude-module PySide6.Qt3DCore `
    --exclude-module PySide6.Qt3DRender `
    --exclude-module PySide6.QtQuick `
    --exclude-module PySide6.QtQml `
    --exclude-module PySide6.QtMultimedia `
    --exclude-module PySide6.QtNetwork `
    --exclude-module PySide6.QtSql `
    --exclude-module PySide6.QtTest `
    main.py

Write-Host "打包完成！输出文件：dist\远眺护眼助手.exe" -ForegroundColor Green
