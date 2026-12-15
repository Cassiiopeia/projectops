# Codex on Windows may run hooks without sh. Probe without reading the JSON
# pipe: WindowsApps can resolve python.exe even when it is only a Store stub.
param([Parameter(Mandatory)][string] $Hook)
$ErrorActionPreference = 'Stop'
foreach ($name in 'python.exe', 'py.exe', 'python3.exe') {
    $python = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$python) { continue }
    $options = @()
    if ($name -eq 'py.exe') { $options = @('-3') }
    & $python.Source @options -I -c 'import sys; sys.exit(sys.version_info.major != 3)'
    if ($LASTEXITCODE -ne 0) { continue }
    & $python.Source @options (Join-Path $PSScriptRoot $Hook)
    exit $LASTEXITCODE
}
throw 'projectops hooks require Python 3 on PATH (python, py -3 or python3).'
