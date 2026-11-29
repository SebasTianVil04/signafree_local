param(
    [switch]$DryRun,
    [string]$ExternalBackupDir = $env:SIGNAFREE_EXTERNAL_BACKUP_DIR,
    [string]$OffsiteBackupDir = $env:SIGNAFREE_OFFSITE_BACKUP_DIR,
    [int]$RetentionDays = $(if ($env:SIGNAFREE_BACKUP_RETENTION_DAYS) { [int]$env:SIGNAFREE_BACKUP_RETENTION_DAYS } else { 30 }),
    [string]$ComposeProject = $(if ($env:SIGNAFREE_COMPOSE_PROJECT) { $env:SIGNAFREE_COMPOSE_PROJECT } else { "" }),
    [string]$Database = "signafree",
    [string]$DatabaseUser = "signafree"
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")
$backupRoot = Join-Path (Get-Location) "automatizacion\backups"
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$dumpName = "signafree-$stamp.dump"
$dumpPath = Join-Path $backupRoot $dumpName

Write-Host "Copia 1 (volumen PostgreSQL): pgdata"
if ($DryRun) {
    Write-Host "DRY-RUN: no se ejecutará docker ni se copiarán archivos."
    Write-Host "Destino local propuesto: $dumpPath"
    Write-Host "Copia 2 externa: $ExternalBackupDir"
    Write-Host "Copia 3 fuera del equipo: $OffsiteBackupDir"
    exit 0
}

New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker no está disponible en PATH."
}

$composeArgs = @()
if ($ComposeProject) {
    $composeArgs += @("--project-name", $ComposeProject)
}

$containerId = & docker compose @composeArgs ps -q db
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($containerId)) {
    throw "El contenedor PostgreSQL no está disponible."
}

$containerId = $containerId.Trim()
$comandoDump = "docker exec $containerId pg_dump -Fc -U $DatabaseUser -d $Database > `"$dumpPath`""
cmd.exe /d /c $comandoDump
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $dumpPath) -or (Get-Item $dumpPath).Length -eq 0) {
    throw "El respaldo PostgreSQL falló."
}

$containerDump = "/tmp/$dumpName"
& docker cp $dumpPath "${containerId}:$containerDump"
if ($LASTEXITCODE -ne 0) {
    throw "No se pudo copiar el dump al contenedor para verificarlo."
}
$listOutput = & docker exec $containerId pg_restore --list $containerDump
if ($LASTEXITCODE -ne 0) {
    throw "No se pudo verificar el archivo con pg_restore --list."
}

$hash = (Get-FileHash -Algorithm SHA256 -Path $dumpPath).Hash.ToLowerInvariant()
Set-Content -Path "$dumpPath.sha256" -Value "$hash  $dumpName" -Encoding ASCII
& docker exec $containerId rm -f $containerDump

if ($ExternalBackupDir) {
    New-Item -ItemType Directory -Force -Path $ExternalBackupDir | Out-Null
    Copy-Item $dumpPath -Destination $ExternalBackupDir -Force
    Copy-Item "$dumpPath.sha256" -Destination $ExternalBackupDir -Force
}

if ($OffsiteBackupDir) {
    New-Item -ItemType Directory -Force -Path $OffsiteBackupDir | Out-Null
    Copy-Item $dumpPath -Destination $OffsiteBackupDir -Force
    Copy-Item "$dumpPath.sha256" -Destination $OffsiteBackupDir -Force
}

Get-ChildItem $backupRoot -Filter "*.dump" |
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$RetentionDays) } |
    Remove-Item -Force

Write-Host "Respaldo creado: $dumpPath"
Write-Host "SHA-256: $hash"
