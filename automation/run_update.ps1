# Aggiorna data/indices.json e pubblica solo se i valori sono cambiati.
# Pensato per l'Utilità di pianificazione di Windows. Registro: update.log
$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$log = Join-Path $repo 'update.log'

function Log($text) {
    Add-Content -Path $log -Encoding UTF8 -Value ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $text)
}

function Run($label, $file, $arguments) {
    $output = & $file @arguments 2>&1 | Out-String
    $code = $LASTEXITCODE
    if ($output.Trim()) { Log ("{0}: {1}" -f $label, $output.Trim()) }
    if ($code -ne 0) {
        Log ("{0}: errore {1}, mi fermo senza pubblicare" -f $label, $code)
        exit $code
    }
}

Log 'Avvio'
if (git status --porcelain --untracked-files=no) {
    Log 'Ci sono modifiche locali non salvate, mi fermo'
    exit 1
}
Run 'git pull' 'git' @('pull', '--quiet', '--ff-only', 'origin', 'master')

$venv = Join-Path $repo '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $python)) { Run 'venv' 'py' @('-3', '-m', 'venv', $venv) }
Run 'pip' $python @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', 'automation/requirements.txt')
Run 'aggiornamento' $python @('automation/update_energy_data.py', '--output', 'data/indices.json')

# La sola data di aggiornamento non basta per pubblicare.
$changed = git diff --unified=0 -- data/indices.json |
    Where-Object { $_ -match '^[+-](?![+-])' -and $_ -notmatch '"last_updated"' }
if (-not $changed) {
    git checkout --quiet -- data/indices.json
    Log 'Nessun valore nuovo'
    exit 0
}

Run 'git add' 'git' @('add', 'data/indices.json')
Run 'git commit' 'git' @('commit', '--quiet', '-m', 'data: aggiorna i valori energetici ufficiali')
Run 'git push' 'git' @('push', '--quiet', 'origin', 'HEAD:master')
Log 'Valori nuovi pubblicati'
