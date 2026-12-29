[CmdletBinding()]
param(
  [string]$InstallDir = $(
    if ($env:CODEX_UNLOCK_HOME) { $env:CODEX_UNLOCK_HOME }
    else { Join-Path $env:USERPROFILE 'CodexUnlock' }
  ),
  [switch]$NoShortcut
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$src = Join-Path $root 'dist\CodexUnlock.exe'
if (-not (Test-Path -LiteralPath $src)) {
  throw "Run build_exe.ps1 first to produce $src"
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
$dst = Join-Path $InstallDir 'CodexUnlock.exe'
Copy-Item -LiteralPath $src -Destination $dst -Force

if (-not $NoShortcut) {
  $ws = New-Object -ComObject WScript.Shell
  $dirs = @([Environment]::GetFolderPath('Desktop'), $InstallDir) | Select-Object -Unique
  foreach ($dir in $dirs) {
    if (-not $dir) { continue }
    if (-not (Test-Path -LiteralPath $dir)) { continue }
    $lnkPath = Join-Path $dir 'CodexUnlock.lnk'
    $lnk = $ws.CreateShortcut($lnkPath)
    $lnk.TargetPath = $dst
    $lnk.WorkingDirectory = $InstallDir
    $lnk.Description = 'Codex UNLOCK switch'
    $lnk.Save()
  }
}

Write-Host "installed: $dst"
Write-Host "data dir : $(Join-Path $InstallDir 'data')"
