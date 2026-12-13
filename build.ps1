$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$projectRoot = $PSScriptRoot
$buildRoot = Join-Path $projectRoot '.build'
$venvPython = Join-Path $buildRoot 'venv\Scripts\python.exe'
$exePath = Join-Path $projectRoot 'dist\NotesDashboard.exe'
$iconPath = Join-Path $projectRoot 'dashboard.ico'
$stylePath = Join-Path $projectRoot 'dashboard.qss'

function Assert-DashboardNotRunning {
    $running = @(Get-CimInstance Win32_Process | Where-Object {
        $_.Name -ieq 'NotesDashboard.exe' -or
        ($_.Name -match '^python(?:w|3(?:\.\d+)?)?\.exe$' -and
         $_.CommandLine -match '(?i)(?:^|[\\/"\s])dashboard\.py(?=$|["\s])')
    })
    if ($running.Count -gt 0) {
        $processIds = ($running | ForEach-Object { $_.ProcessId }) -join ', '
        throw "Notes Dashboard is running (process ID: $processIds). Close the app and run build.ps1 again."
    }
}

function Invoke-Python {
    param([string]$Executable, [string[]]$PythonArguments)
    & $Executable @PythonArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code ${LASTEXITCODE}: $Executable $($PythonArguments -join ' ')"
    }
}

try {
    Assert-DashboardNotRunning

    if (-not (Test-Path -LiteralPath $venvPython)) {
        $python = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if (-not $python) {
            throw 'Python was not found on PATH. Install Python and enable its PATH option, then retry.'
        }
        Write-Host 'Creating the build environment...'
        Invoke-Python $python.Source @('-m', 'venv', (Join-Path $buildRoot 'venv'))
    }

    Write-Host 'Installing dependencies...'
    Invoke-Python $venvPython @('-m', 'pip', 'install', '-r', (Join-Path $projectRoot 'requirements.txt'))

    Assert-DashboardNotRunning
    Write-Host 'Building Notes Dashboard...'
    Invoke-Python $venvPython @(
        '-m', 'PyInstaller', '--noconfirm', '--onefile', '--windowed',
        '--name', 'NotesDashboard', '--icon', $iconPath,
        '--add-data', "$iconPath;.",
        '--add-data', "$stylePath;.",
        '--distpath', (Join-Path $projectRoot 'dist'),
        '--workpath', (Join-Path $buildRoot 'work'),
        '--specpath', (Join-Path $buildRoot 'spec'),
        (Join-Path $projectRoot 'dashboard.py')
    )
    if (-not (Test-Path -LiteralPath $exePath -PathType Leaf)) {
        throw "Build finished without creating the expected executable: $exePath"
    }

    $launchPath = $exePath.Replace("'", "''")
    Write-Host ''
    Write-Host 'Build complete. Open the app with:'
    Write-Host "  & '$launchPath'"
    Write-Host ''
    Write-Host 'Once the app is open, right-click its taskbar icon and select "Pin to taskbar".'
}
catch {
    Write-Error $_
    exit 1
}
