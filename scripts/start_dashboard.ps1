param(
    [string]$ConfigFile,
    [ValidateRange(1, 65535)][int]$Port = 8501
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$config = @{}
if ($ConfigFile) {
    $path = (Get-Item -LiteralPath $ConfigFile).FullName
    foreach ($line in [IO.File]::ReadLines($path)) {
        if ($line -notmatch '^\s*(?:export\s+)?(DEEPSEEK_API_KEY|DEEPSEEK_MODEL|LLM_API_KEY|LLM_MODEL|LLM_BASE_URL)\s*=\s*(.*)$') { continue }
        $name = $Matches[1]
        $value = $Matches[2].Trim()
        if ($value -match '^"([^"]*)"\s*(?:#.*)?$' -or $value -match "^'([^']*)'\s*(?:#.*)?$") {
            $value = $Matches[1]
        } elseif ($value.StartsWith('"') -or $value.StartsWith("'")) {
            throw 'Invalid quoted value in the dashboard configuration.'
        } else {
            $value = ($value -replace '\s+#.*$', '').Trim()
        }
        $config[$name] = $value
    }
}

# Prefer an explicitly supplied credential over an inherited one.
if ($config.ContainsKey('DEEPSEEK_API_KEY') -or $config.ContainsKey('LLM_API_KEY')) {
    $specificKey = $config['DEEPSEEK_API_KEY']
    $genericKey = $config['LLM_API_KEY']
} else {
    $specificKey = $env:DEEPSEEK_API_KEY
    $genericKey = $env:LLM_API_KEY
}
if ($genericKey -and -not $specificKey) {
    $baseUrl = $config['LLM_BASE_URL']
    if (-not $baseUrl) { $baseUrl = $env:LLM_BASE_URL }
    $uri = $null
    if (-not $baseUrl -or -not [Uri]::TryCreate($baseUrl, [UriKind]::Absolute, [ref]$uri) -or
        $uri.Scheme -ne 'https' -or $uri.IdnHost -ne 'api.deepseek.com' -or
        $uri.Port -ne 443 -or $uri.UserInfo) {
        throw 'LLM_API_KEY requires an official DeepSeek HTTPS base URL. Set LLM_BASE_URL to https://api.deepseek.com.'
    }
}
$key = if ($specificKey) { $specificKey } else { $genericKey }
$model = $config['DEEPSEEK_MODEL']
if (-not $model) { $model = $config['LLM_MODEL'] }
if (-not $model) { $model = $env:DEEPSEEK_MODEL }
if (-not $model -and $genericKey -and -not $specificKey) { $model = $env:LLM_MODEL }

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
}
$start = New-Object System.Diagnostics.ProcessStartInfo
$start.FileName = $python
$start.WorkingDirectory = $root
$start.Arguments = "-m streamlit run app.py --server.address 127.0.0.1 --server.port $Port --server.headless true"
$start.UseShellExecute = $false
$start.EnvironmentVariables.Remove('LLM_API_KEY')
$start.EnvironmentVariables.Remove('DEEPSEEK_API_KEY')
if ($key) { $start.EnvironmentVariables['DEEPSEEK_API_KEY'] = $key }
if ($model) { $start.EnvironmentVariables['DEEPSEEK_MODEL'] = $model }

$server = [Diagnostics.Process]::Start($start)
try {
    $server.WaitForExit()
    $exitCode = $server.ExitCode
} finally {
    if (-not $server.HasExited) { $server.Kill() }
    $server.Dispose()
}
exit $exitCode
