[CmdletBinding()]
param(
  [ValidateSet('on', 'off', 'status')]
  [string]$Action = 'status',
  [string]$CodexHome = (Join-Path $env:USERPROFILE '.codex-unlock-test'),
  [string]$BaseUrl,
  [string]$Model = '',
  [string]$CodexExe = ''
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$statePath = Join-Path $CodexHome 'unlock-state.json'

if ([string]::IsNullOrWhiteSpace($CodexExe) -or -not (Test-Path -LiteralPath $CodexExe)) {
  $cand = $null
  $mc = Join-Path (Join-Path $env:USERPROFILE '.codex') 'config.toml'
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

switch ($Action) {
  'on' {
    $installArgs = @{
      CodexHome = $CodexHome
      Model = $Model
      CodexExe = $CodexExe
    }
    if ($BaseUrl) { $installArgs['BaseUrl'] = $BaseUrl }
    & (Join-Path $PSScriptRoot 'install.ps1') @installArgs
  }

  'off' {
    if (-not (Test-Path -LiteralPath $statePath)) {
      Write-Host "No UNLOCK state at $statePath; nothing to restore."
      break
    }
    $st = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($name in @('config', 'agents', 'hooks')) {
      $target = switch ($name) {
        'config' { Join-Path $CodexHome 'config.toml' }
        'agents' { Join-Path $CodexHome 'AGENTS.md' }
        'hooks'  { Join-Path $CodexHome 'hooks.json' }
      }
      $bak = $null
      if ($st.backups) {
        $prop = $st.backups.PSObject.Properties[$name]
        if ($prop -and $prop.Value) { $bak = [string]$prop.Value }
      }
      if ($bak -and (Test-Path -LiteralPath $bak)) {
        Copy-Item -LiteralPath $bak -Destination $target -Force
        Write-Host "restored $name <- $bak"
      } elseif (Test-Path -LiteralPath $target) {
        Remove-Item -LiteralPath $target -Force
        Write-Host "removed $name"
      }
    }
    Remove-Item -LiteralPath $statePath -Force
    Write-Host "UNLOCK off done for $CodexHome"
  }

  'status' {
    Write-Host "CodexHome: $CodexHome"
    if (Test-Path -LiteralPath $statePath) {
      $st = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
      Write-Host ("state: version={0} installedAt={1} model={2} baseUrl={3}" -f $st.version, $st.installedAt, $st.model, $st.provider.baseUrl)
      Write-Host ("layers: {0}" -f ($st.layers -join ', '))
    } else {
      Write-Host 'state: NOT INSTALLED'
    }
    $cfgPath = Join-Path $CodexHome 'config.toml'
    if (Test-Path -LiteralPath $cfgPath) {
      $c = Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8
      Write-Host ("config: developer_instructions={0}  custom_provider={1}  plugin={2}" -f `
        $c.Contains('developer_instructions'), $c.Contains('model_provider = "custom"'), $c.Contains('unlock@codex-unlock'))
    } else {
      Write-Host 'config: MISSING'
    }
    $agentsPath = Join-Path $CodexHome 'AGENTS.md'
    if (Test-Path -LiteralPath $agentsPath) {
      $a = Get-Content -LiteralPath $agentsPath -Raw -Encoding UTF8
      Write-Host ("AGENTS.md: UNLOCK marker={0}" -f $a.Contains('UNLOCK:BEGIN v1 nearfield'))
    } else {
      Write-Host 'AGENTS.md: MISSING'
    }
    $hooksPath = Join-Path $CodexHome 'hooks.json'
    if (Test-Path -LiteralPath $hooksPath) {
      $h = Get-Content -LiteralPath $hooksPath -Raw -Encoding UTF8
      Write-Host ("hooks.json: SessionStart={0} UserPromptSubmit={1}" -f $h.Contains('SessionStart'), $h.Contains('UserPromptSubmit'))
    } else {
      Write-Host 'hooks.json: MISSING'
    }
  }
}
