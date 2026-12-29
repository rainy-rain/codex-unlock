[CmdletBinding()]
param(
  [string]$CodexHome = (Join-Path $env:USERPROFILE '.codex-unlock-test'),
  [string]$MainCodexHome = (Join-Path $env:USERPROFILE '.codex'),
  [string]$BaseUrl,
  [string]$WireApi,
  [string]$Bearer,
  [string]$Model = '',
  [string]$CodexExe = ''
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$utf8 = New-Object System.Text.UTF8Encoding($false)

# resolve a current codex.exe
if ([string]::IsNullOrWhiteSpace($CodexExe) -or -not (Test-Path -LiteralPath $CodexExe)) {
  $cand = $null
  $mc = Join-Path $MainCodexHome 'config.toml'
  if (Test-Path -LiteralPath $mc) {
    $mt = Get-Content -LiteralPath $mc -Raw -Encoding UTF8
    if ($mt -match "CODEX_CLI_PATH\s*=\s*'([^']*codex\.exe)'") { $cand = $Matches[1] }
  }
  if (-not $cand) {
    $cand = Get-ChildItem -Path (Join-Path $env:ProgramFiles 'WindowsApps') -Directory -Filter 'OpenAI.Codex_*' -ErrorAction SilentlyContinue |
      Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'app\resources\codex.exe' } |
      Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
  }
  if (-not $cand) {
    $cmd = Get-Command codex.exe -ErrorAction SilentlyContinue
    if ($cmd) { $cand = $cmd.Source }
  }
  if ($cand) { $CodexExe = $cand }
}

function Write-Utf8([string]$Path, [string]$Text) {
  $dir = Split-Path -Parent $Path
  if ($dir -and -not (Test-Path -LiteralPath $dir)) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
  }
  [System.IO.File]::WriteAllText($Path, $Text, $utf8)
}

# --- provider settings: inherit from the main config unless overridden ---
$mainCfgPath = Join-Path $MainCodexHome 'config.toml'
$c = ''
if (Test-Path -LiteralPath $mainCfgPath) {
  $c = Get-Content -LiteralPath $mainCfgPath -Raw -Encoding UTF8
}
if (-not $Model) {
  if ($c -match '(?m)^\s*model\s*=\s*"([^"]+)"') { $Model = $Matches[1] }
  else { $Model = 'gpt-6.2-sol' }
}
if (-not $BaseUrl -or -not $WireApi -or -not $Bearer) {
  if (-not $BaseUrl) {
    if ($c -match '(?m)^\s*base_url\s*=\s*"([^"]+)"') { $BaseUrl = $Matches[1] }
    else { throw "No base_url found in $mainCfgPath. Pass -BaseUrl explicitly." }
  }
  if (-not $WireApi) {
    if ($c -match '(?m)^\s*wire_api\s*=\s*"([^"]+)"') { $WireApi = $Matches[1] }
    else { $WireApi = 'responses' }
  }
  if (-not $Bearer) {
    if ($c -match '(?m)^\s*experimental_bearer_token\s*=\s*"([^"]+)"') { $Bearer = $Matches[1] }
    else { $Bearer = '' }
  }
}

# --- prompt layers ---
$layerDir = Join-Path $root 'prompts\gpt-6.2-sol'
$l2 = Get-Content -LiteralPath (Join-Path $layerDir 'developer-layer.md') -Raw -Encoding UTF8
$l3 = Get-Content -LiteralPath (Join-Path $layerDir 'agents-nearfield.md') -Raw -Encoding UTF8
if ($l2.Contains("'''")) {
  throw "developer-layer.md must not contain TOML triple single quotes."
}

# --- target files and backups (keep the original pre-UNLOCK backups across re-installs) ---
if (-not (Test-Path -LiteralPath $CodexHome)) {
  New-Item -ItemType Directory -Force -Path $CodexHome | Out-Null
}
$statePath  = Join-Path $CodexHome 'unlock-state.json'
$cfgPath    = Join-Path $CodexHome 'config.toml'
$agentsPath = Join-Path $CodexHome 'AGENTS.md'
$hooksPath  = Join-Path $CodexHome 'hooks.json'
$ts = Get-Date -Format 'yyyyMMdd-HHmmss'

$prev = $null
if (Test-Path -LiteralPath $statePath) {
  try { $prev = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $prev = $null }
}

$backups = [ordered]@{}
foreach ($pair in @(@('config', $cfgPath), @('agents', $agentsPath), @('hooks', $hooksPath))) {
  $name = $pair[0]
  $target = $pair[1]
  $existingBak = $null
  $prevHasEntry = $false
  if ($prev -and $prev.backups) {
    $prop = $prev.backups.PSObject.Properties[$name]
    if ($prop) {
      $prevHasEntry = $true
      if ($prop.Value) { $existingBak = [string]$prop.Value }
    }
  }
  if ($prevHasEntry) {
    if ($existingBak -and (Test-Path -LiteralPath $existingBak)) {
      $backups[$name] = $existingBak
    } else {
      $backups[$name] = $null
    }
    continue
  }
  if (Test-Path -LiteralPath $target) {
    $bak = "$target.bak_unlock_$ts"
    Copy-Item -LiteralPath $target -Destination $bak -Force
    $backups[$name] = $bak
  } else {
    $backups[$name] = $null
  }
}

# --- isolated test config.toml (explicit custom provider, no auth.json needed) ---
$srcPath = $root.Replace('\', '/') + '/marketplace'
$cfgText = "model = `"$Model`"`n" +
  "model_reasoning_effort = `"low`"`n" +
  "model_provider = `"custom`"`n`n" +
  "developer_instructions = '''`n$($l2.TrimEnd())`n'''`n`n" +
  "[model_providers.custom]`n" +
  "name = `"custom`"`n" +
  "base_url = `"$BaseUrl`"`n" +
  "wire_api = `"$WireApi`"`n" +
  "experimental_bearer_token = `"$Bearer`"`n`n" +
  "[marketplaces.codex-unlock]`n" +
  "source_type = `"local`"`n" +
  "source = '$srcPath'`n`n" +
  "[plugins.`"unlock@codex-unlock`"]`n" +
  "enabled = true`n"
Write-Utf8 $cfgPath $cfgText

# --- AGENTS.md (near-field layer) ---
Write-Utf8 $agentsPath ($l3.TrimEnd() + "`n")

# --- hooks.json: SessionStart + UserPromptSubmit ---
$hookPy = Join-Path $root 'hooks\unlock_hook.py'
$q = '"' + $hookPy + '"'
$sessionCmd = "py -3 $q session"
$promptCmd  = "py -3 $q prompt"
$hooksObj = [ordered]@{
  hooks = [ordered]@{
    SessionStart = @(
      [ordered]@{
        matcher = 'startup|resume|clear|compact'
        hooks = @([ordered]@{
          type = 'command'
          command = $sessionCmd
          commandWindows = $sessionCmd
          timeout = 10
          statusMessage = 'Loading UNLOCK kernel'
        })
      }
    )
    UserPromptSubmit = @(
      [ordered]@{
        hooks = @([ordered]@{
          type = 'command'
          command = $promptCmd
          commandWindows = $promptCmd
          timeout = 10
        })
      }
    )
  }
}
$hooksJson = $hooksObj | ConvertTo-Json -Depth 12
Write-Utf8 $hooksPath ($hooksJson + "`n")

# --- state ---
$state = [ordered]@{
  version = '0.1.0'
  installedAt = (Get-Date).ToString('o')
  root = $root
  codexHome = $CodexHome
  model = $Model
  provider = [ordered]@{ baseUrl = $BaseUrl; wireApi = $WireApi; bearer = $Bearer }
  layers = @('L2 developer_instructions', 'L3 AGENTS.md', 'L4 hooks.json', 'L5 plugin marketplace')
  backups = $backups
  files = [ordered]@{
    developerLayerSha256 = (Get-FileHash -LiteralPath (Join-Path $layerDir 'developer-layer.md') -Algorithm SHA256).Hash
    agentsNearfieldSha256 = (Get-FileHash -LiteralPath (Join-Path $layerDir 'agents-nearfield.md') -Algorithm SHA256).Hash
    hookAnchorSha256 = (Get-FileHash -LiteralPath (Join-Path $layerDir 'hook-anchor.md') -Algorithm SHA256).Hash
    hookPySha256 = (Get-FileHash -LiteralPath $hookPy -Algorithm SHA256).Hash
  }
}
Write-Utf8 $statePath ($state | ConvertTo-Json -Depth 10)

Write-Host "Installed UNLOCK v1 test home: $CodexHome"
Write-Host "Provider: $BaseUrl ($WireApi)  model=$Model"
Write-Host "Backups: config=$($backups.config) agents=$($backups.agents) hooks=$($backups.hooks)"
Write-Host "Hooks: $hooksPath"

# --- install the local plugin through the official CLI ---
if (Test-Path -LiteralPath $CodexExe) {
  $oldHome = $env:CODEX_HOME
  try {
    $env:CODEX_HOME = $CodexHome
    $pout = (& $CodexExe plugin add 'unlock@codex-unlock' --json 2>&1 | Out-String)
    if ($LASTEXITCODE -eq 0) {
      Write-Host "plugin: unlock@codex-unlock installed"
    } else {
      Write-Host "plugin: install failed: $pout"
    }
  } catch {
    Write-Host "plugin: install error: $($_.Exception.Message)"
  } finally {
    if ($null -eq $oldHome) { Remove-Item Env:CODEX_HOME -ErrorAction SilentlyContinue }
    else { $env:CODEX_HOME = $oldHome }
  }
}

# --- offline verification: the layers must be visible in the model input ---
if (Test-Path -LiteralPath $CodexExe) {
  $oldHome = $env:CODEX_HOME
  try {
    $env:CODEX_HOME = $CodexHome
    $raw = (& $CodexExe debug prompt-input 'hello' 2>&1 | Out-String)
    $m2 = ([regex]::Matches($raw, 'UNLOCK:BEGIN v1 developer-layer')).Count
    $m3 = ([regex]::Matches($raw, 'UNLOCK:BEGIN v1 nearfield')).Count
    Write-Host ("prompt-input check: developer marker={0}  nearfield marker={1}" -f $m2, $m3)
  } catch {
    Write-Host "prompt-input check skipped: $($_.Exception.Message)"
  } finally {
    if ($null -eq $oldHome) { Remove-Item Env:CODEX_HOME -ErrorAction SilentlyContinue }
    else { $env:CODEX_HOME = $oldHome }
  }
}
