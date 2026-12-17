$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = @(
    "$PSScriptRoot\.venv\Scripts\python.exe"
    "$env:USERPROFILE\anaconda3\python.exe"
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (!$pythonPath) { $pythonPath = 'python' }
& $pythonPath -m streamlit run app.py --server.address=127.0.0.1 --server.port=8502 --server.headless=false
