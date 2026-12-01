param(
    [string]$Hora = "02:00",
    [string]$ExternalBackupDir = "",
    [string]$OffsiteBackupDir = "",
    [string]$TaskName = "SignaFree-Respaldo-Diario"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$script = Join-Path $repoRoot "scripts\backup\respaldo-3-2-1.ps1"

if (-not (Get-Command schtasks.exe -ErrorAction SilentlyContinue)) {
    throw "schtasks.exe no está disponible."
}

$argumentos = "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
if ($ExternalBackupDir) {
    $argumentos += " -ExternalBackupDir `"$ExternalBackupDir`""
}
if ($OffsiteBackupDir) {
    $argumentos += " -OffsiteBackupDir `"$OffsiteBackupDir`""
}

$tr = "powershell.exe $argumentos"
& schtasks.exe /Create /TN $TaskName /TR $tr /SC DAILY /ST $Hora /RL LIMITED /F
if ($LASTEXITCODE -ne 0) {
    throw "No se pudo registrar la tarea programada."
}

Write-Host "Tarea registrada: $TaskName"
Write-Host "Horario diario: $Hora"
