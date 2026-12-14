<#
.SYNOPSIS
Run one Kline service in the foreground using native Python. Stop with Ctrl+C.
.DESCRIPTION
Use a separate terminal for each service. Supply KLINE_SECRET_KEY,
KLINE_DB_NAME, KLINE_DB_HOST, KLINE_DB_PORT, KLINE_DB_USER, KLINE_DB_PASSWORD,
KLINE_REDIS_HOST, KLINE_REDIS_PORT and KLINE_REDIS_PASSWORD through the process
environment. Web and Worker also require KLINE_DEFAULT_PASSWORD. PostgreSQL
(with vector enabled) and Redis must already be running. No database service
is started or stopped here.

On a new installation, sync the locked Python environment, run both UI builds,
set KLINE_DEFAULT_PASSWORD and run -Prepare once. This explicitly collects
static files and migrates the selected database before serving. Normal startup
does neither. Model is loopback-only. Web listens on loopback unless an
explicit bind address is provided.
.EXAMPLE
pwsh -File scripts/start_kline.ps1 -Service Web -Port 18080 -Prepare
.EXAMPLE
pwsh -File scripts/start_kline.ps1 -Service Worker
.EXAMPLE
pwsh -File scripts/start_kline.ps1 -Service Model
#>
[CmdletBinding()]
param(
    [ValidateSet('Web', 'Worker', 'Model')]
    [string]$Service = 'Web',
    [ValidateRange(1, 65535)]
    [int]$Port,
    [System.Net.IPAddress]$BindAddress = [System.Net.IPAddress]::Loopback,
    [switch]$Prepare
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Missing .venv. Run uv sync --frozen in the project directory.'
}
if ($Prepare -and $Service -ne 'Web') {
    throw '-Prepare is only available for the Web service.'
}
if ($Service -eq 'Worker' -and ($PSBoundParameters.ContainsKey('Port') -or $PSBoundParameters.ContainsKey('BindAddress'))) {
    throw 'Worker does not listen on an HTTP port.'
}
if ($Service -eq 'Model' -and -not [System.Net.IPAddress]::IsLoopback($BindAddress)) {
    throw 'Model must use a loopback address.'
}

$required = @('KLINE_SECRET_KEY', 'KLINE_DB_NAME', 'KLINE_DB_HOST', 'KLINE_DB_PORT', 'KLINE_DB_USER',
              'KLINE_DB_PASSWORD', 'KLINE_REDIS_HOST', 'KLINE_REDIS_PORT', 'KLINE_REDIS_PASSWORD')
if ($Service -ne 'Model') { $required += 'KLINE_DEFAULT_PASSWORD' }
$missing = @($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_)) })
if ($missing.Count) { throw "Set the required environment variables: $($missing -join ', ')." }

function Assert-KlinePort([string]$Name, [string]$Value) {
    if ($Value -notmatch '^\d{1,5}$' -or [int]$Value -lt 1 -or [int]$Value -gt 65535) {
        throw "$Name must be a port between 1 and 65535."
    }
}

Assert-KlinePort 'KLINE_DB_PORT' $env:KLINE_DB_PORT
Assert-KlinePort 'KLINE_REDIS_PORT' $env:KLINE_REDIS_PORT
if (-not $PSBoundParameters.ContainsKey('Port')) {
    $Port = 18080
    if ($Service -eq 'Model') {
        $Port = 11636
        if ($env:KLINE_LOCAL_MODEL_PORT) {
            Assert-KlinePort 'KLINE_LOCAL_MODEL_PORT' $env:KLINE_LOCAL_MODEL_PORT
            $Port = [int]$env:KLINE_LOCAL_MODEL_PORT
        }
    }
}
if ($Service -eq 'Web') {
    $ui = if ($Prepare) { 'ui\dist' } else { 'apps\static' }
    foreach ($app in 'admin', 'chat') {
        if (-not (Test-Path -LiteralPath (Join-Path $root "$ui\$app\index.html") -PathType Leaf)) {
            throw "Missing $ui\$app\index.html. Build both UI targets, then use -Prepare."
        }
    }
}

$settings = @{
    KLINE_CONFIG_TYPE = 'ENV'
    SERVER_NAME = if ($Service -eq 'Model') { 'local_model' } else { 'web' }
    DJANGO_SETTINGS_MODULE = 'kline.settings'
    PYTHONPATH = Join-Path $root 'apps'
    PYTHONUTF8 = '1'
}
$defaults = @{
    KLINE_LOG_DIR = Join-Path $root 'data\logs'
    KLINE_EMBEDDING_MODEL_PATH = Join-Path $root 'data\model\embedding'
    HF_HOME = Join-Path $root 'data\model\base'
    TMPDIR = Join-Path $root 'tmp'
}
foreach ($name in $defaults.Keys) {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name))) {
        $settings[$name] = $defaults[$name]
    }
}

# Limit all configuration changes to the duration of the foreground command.
$previous = @{}
Push-Location -LiteralPath $root
try {
    foreach ($name in $settings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name)
        [Environment]::SetEnvironmentVariable($name, $settings[$name])
    }
    if ($Prepare) {
        foreach ($step in 'collect_static', 'upgrade_db') {
            & $python main.py $step
            if ($LASTEXITCODE -ne 0) { throw "Kline $step failed (exit $LASTEXITCODE)." }
        }
    }
    if ($Service -eq 'Worker') {
        & $python -m celery -A ops.celery:app worker -Q celery,model --pool=solo --concurrency=1 --loglevel=info
    } else {
        & $python -m uvicorn kline.wsgi.native:application --interface wsgi --lifespan off --host $BindAddress.IPAddressToString --port $Port --no-proxy-headers --no-access-log
    }
    if ($LASTEXITCODE -ne 0) { throw "Kline $Service exited with status $LASTEXITCODE." }
} finally {
    foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name, $previous[$name]) }
    Pop-Location
}
