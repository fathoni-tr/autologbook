# Windows: pasang agent dan jalankan tiap menit lewat Task Scheduler. Tidak perlu admin.
$ErrorActionPreference = "Stop"
$agent = Join-Path $PSScriptRoot "agent"
$cfg = Join-Path $agent "config.yaml"
if (-not (Test-Path $cfg)) {
  Copy-Item (Join-Path $agent "config.example.yaml") $cfg
  Write-Host "Isi dulu $cfg, lalu jalankan script ini lagi."; exit
}
$venv = Join-Path $agent ".venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) { python -m venv $venv; if ($LASTEXITCODE) { throw "Gagal membuat venv. Pasang Python 3.10+ dari python.org." } }
& "$venv\Scripts\python.exe" -m pip install -q -r (Join-Path $agent "requirements.txt")
if ($LASTEXITCODE) { throw "Gagal memasang paket Python." }
$action = New-ScheduledTaskAction -Execute "$venv\Scripts\pythonw.exe" -Argument "agent.py" -WorkingDirectory $agent
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "Autologbook" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host "Selesai. Agent berjalan tiap menit. Log: $agent\agent.log"
Write-Host "Berhenti: Unregister-ScheduledTask -TaskName Autologbook"
