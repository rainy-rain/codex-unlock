$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$dist = Join-Path $root 'dist'
$build = Join-Path $root 'build'

python -m PyInstaller --noconfirm --clean --onefile --console `
  --name CodexUnlock `
  --paths $root `
  --add-data "$root\prompts;prompts" `
  --add-data "$root\marketplace;marketplace" `
  --distpath $dist `
  --workpath $build `
  --specpath $build `
  "$root\app\codex_unlock_gui.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = Join-Path $dist 'CodexUnlock.exe'
Get-Item -LiteralPath $exe | Select-Object FullName, Length, LastWriteTime | Format-List
