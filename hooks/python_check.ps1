# Session start on Windows without sh: say what to install when no usable Python 3 is there.
# Prints nothing when all is well and always exits 0. Same rules and wording as hooks/python_check.sh
$ErrorActionPreference = 'Continue'
try {
    # The agent reads the pipe as UTF-8; Windows PowerShell would send the OEM code page
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    $projectopsHome = if ($env:PROJECTOPS_HOME) { $env:PROJECTOPS_HOME } else { Join-Path $HOME '.projectops' }
    if (Test-Path (Join-Path $projectopsHome 'config/python-check.off')) { exit 0 }
    $minimum = (Get-Content (Join-Path $PSScriptRoot '../src/core/python-minimum.txt') -TotalCount 1).Trim()
    $told = Join-Path $projectopsHome 'work/python-check/told'

    # Only an interpreter that runs counts: python3 > python > py -3
    $newestOldVersion = $null
    $hasStoreStub = $false
    foreach ($name in 'python3', 'python', 'py') {
        $python = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (!$python) { continue }
        $options = @()
        if ($name -eq 'py') { $options = @('-3') }
        $version = & $python.Source @options -E -c 'import sys;print(''%d.%d''%sys.version_info[:2])' 2>$null
        if ($LASTEXITCODE -ne 0 -or "$version" -notmatch '^\d+\.\d+$') {
            if ($python.Source -like '*WindowsApps*') { $hasStoreStub = $true }
            continue
        }
        if ([version]"$version" -ge [version]$minimum) {
            # Fine: forget what was told, so a later breakage is told again
            Remove-Item $told -ErrorAction SilentlyContinue
            exit 0
        }
        if (!$newestOldVersion) { $newestOldVersion = "$version" }
    }

    if ($newestOldVersion) { $state = "too_old $newestOldVersion"; $found = "only Python $newestOldVersion" }
    elseif ($hasStoreStub) { $state = 'store_stub'; $found = 'the Windows Store placeholder, which is not a real Python' }
    else { $state = 'missing'; $found = 'no Python 3' }

    # Once a day, and again as soon as the state changes
    $line = "$(Get-Date -Format 'yyyy-MM-dd') $state"
    if ((Test-Path $told) -and (Get-Content $told -TotalCount 1) -eq $line) { exit 0 }
    New-Item -ItemType Directory -Force (Split-Path $told) -ErrorAction SilentlyContinue | Out-Null
    # LF, so hooks/python_check.sh reads the same record
    try { [System.IO.File]::WriteAllText($told, "$line`n") } catch { }

    Write-Output "[projectops] Python $minimum or newer is needed: projectops skills (issues, commits, reports, reviews, app launching) cannot run on this computer yet. Found: $found."
    if (Get-Command winget -CommandType Application -ErrorAction SilentlyContinue) {
        Write-Output 'Install: winget install -e --id Python.Python.3.13 --override "/passive PrependPath=1"  (or download from https://www.python.org/downloads/)'
    } else {
        Write-Output 'Install: download from https://www.python.org/downloads/ (on Windows, tick "Add python.exe to PATH")'
    }
    Write-Output 'Tell the user this in their language. Ask first and run the command only after they agree; never install on your own. If it asks for an administrator password, the user types it. Afterwards check with `python --version` (a new terminal or session may be needed).'
    Write-Output "To stop this notice, create the file $(Join-Path $projectopsHome 'config/python-check.off')"
} catch { }
exit 0
