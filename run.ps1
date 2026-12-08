# ======================================================================
# run.ps1 — Канонический запуск iskinosfera-orca для Windows PowerShell
# «Правило одного клика»: без параметров, единый перехват Ctrl+C [y/N]
# ======================================================================
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

if ($args.Count -ne 0) {
    [Console]::Error.WriteLine("Использование: .\run.ps1")
    exit 2
}

$ProjectDir = $PSScriptRoot
Set-Location $ProjectDir

$Runner = $null
if (Test-Path -Path "docs\dev\standard\tools\interactive_runner.py" -PathType Leaf) {
    $Runner = "docs\dev\standard\tools\interactive_runner.py"
} elseif (Test-Path -Path "tools\interactive_runner.py" -PathType Leaf) {
    $Runner = "tools\interactive_runner.py"
}

$PythonBin = "python"
if (Test-Path -Path ".venv\Scripts\python.exe" -PathType Leaf) {
    $PythonBin = ".venv\Scripts\python.exe"
}

if ($Runner -and (Get-Command $PythonBin -ErrorAction SilentlyContinue)) {
    & $PythonBin $Runner --name "iskinosfera-orca" -- pnpm run dev
    exit $LASTEXITCODE
}

& pnpm run dev
exit $LASTEXITCODE
