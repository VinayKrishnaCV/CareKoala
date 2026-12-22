param(
    [switch]$Mock,
    [switch]$Lite
)

$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
    throw 'Missing .venv. Install Python 3.12 and run the setup commands in README.md first.'
}

$previousEngine = $env:CAREKOALA_OCR_ENGINE
if ($Lite -and !(Test-Path (Join-Path $projectRoot 'runtime\rapidocr\Scripts\python.exe'))) {
    throw 'Install the optional RapidOCR environment described in README.md before using -Lite.'
}
Push-Location $projectRoot
try {
    & $python scripts\doctor.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    $env:CAREKOALA_PYTHON = $python
    $env:CAREKOALA_OCR_ENGINE = if ($Lite) { 'rapidocr' } else { 'easyocr' }
    $env:CAREKOALA_MOCK = if ($Mock) { '1' } else { '0' }

    Push-Location (Join-Path $projectRoot 'electron-app')
    try {
        if ($Mock) { & npm.cmd start -- --mock } else { & npm.cmd start }
        exit $LASTEXITCODE
    }
    finally {
        Pop-Location
    }
}
finally {
    $env:CAREKOALA_OCR_ENGINE = $previousEngine
    Pop-Location
}
