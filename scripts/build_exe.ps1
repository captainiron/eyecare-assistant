$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "未找到 .venv，请先创建虚拟环境并安装 requirements.txt。"
}

Write-Host "检查 PyInstaller..." -ForegroundColor Cyan
& $Python -m pip show pyinstaller | Out-Null
if ($LASTEXITCODE -ne 0) {
    & $Python -m pip install pyinstaller
}

Write-Host "正在打包独立 Windows 护眼助手 (.exe，含内嵌思源黑体)..." -ForegroundColor Cyan
& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onefile `
    --name "护眼助手" `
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
    main.py

Write-Host "打包完成！输出文件：dist\护眼助手.exe" -ForegroundColor Green
