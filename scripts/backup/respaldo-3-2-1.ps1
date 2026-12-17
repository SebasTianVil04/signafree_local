param(
    [switch]$DryRun,
    [string]$ExternalBackupDir = $env:SIGNAFREE_EXTERNAL_BACKUP_DIR,
    [string]$OffsiteBackupDir = $env:SIGNAFREE_OFFSITE_BACKUP_DIR,
    [int]$RetentionDays = $(if ($env:SIGNAFREE_BACKUP_RETENTION_DAYS) { [int]$env:SIGNAFREE_BACKUP_RETENTION_DAYS } else { 30 }),
    [string]$ComposeProject = $(if ($env:SIGNAFREE_COMPOSE_PROJECT) { $env:SIGNAFREE_COMPOSE_PROJECT } else { "" }),
    [string]$Database = "signafree",
    [string]$DatabaseUser = "signafree",
    [string[]]$Volumes = @("signafree-local_modelos_entrenados")
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")
$backupRoot = Join-Path (Get-Location) "automatizacion\backups"
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$dumpName = "signafree-$stamp.dump"
$dumpPath = Join-Path $backupRoot $dumpName
$globalsPath = Join-Path $backupRoot "signafree-$stamp.globals.sql"
$sumPath = Join-Path $backupRoot "signafree-$stamp.sha256"

Write-Host "Copia 1 (volumen PostgreSQL): pgdata + dump local"
if ($DryRun) {
    Write-Host "DRY-RUN: no se ejecutara docker ni se copiaran archivos."
    Write-Host "Dump local propuesto: $dumpPath"
    Write-Host "Roles (globals) propuesto: $globalsPath"
    Write-Host "Volumenes a respaldar: $($Volumes -join ', ')"
    Write-Host "Copia 2 externa: $ExternalBackupDir"
    Write-Host "Copia 3 fuera del equipo: $OffsiteBackupDir"
    Write-Host "Retencion: $RetentionDays dias"
    exit 0
}

New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker no esta disponible en PATH."
}

$composeArgs = @()
if ($ComposeProject) { $composeArgs += @("--project-name", $ComposeProject) }

$salida = @(& docker compose @composeArgs ps -q db)
$codigo = $LASTEXITCODE
$containerId = $salida | Select-Object -First 1
if ($codigo -ne 0 -or [string]::IsNullOrWhiteSpace($containerId)) {
    throw "El contenedor PostgreSQL no esta disponible (codigo $codigo)."
}
$containerId = $containerId.Trim()

# 1) Dump de la base
cmd.exe /d /c "docker exec $containerId pg_dump -Fc -U $DatabaseUser -d $Database > `"$dumpPath`""
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $dumpPath) -or (Get-Item $dumpPath).Length -eq 0) {
    throw "El respaldo PostgreSQL fallo."
}

# 2) Roles y contrasenas (el dump no los incluye). Archivo sensible: no compartir.
cmd.exe /d /c "docker exec $containerId pg_dumpall --globals-only -U $DatabaseUser > `"$globalsPath`""
if ($LASTEXITCODE -ne 0 -or (Get-Item $globalsPath).Length -eq 0) {
    throw "El respaldo de roles (globals) fallo."
}

# 3) Verificar legibilidad del dump
$containerDump = "/tmp/$dumpName"
& docker cp $dumpPath "${containerId}:$containerDump"
if ($LASTEXITCODE -ne 0) { throw "No se pudo copiar el dump al contenedor para verificarlo." }
& docker exec $containerId pg_restore --list $containerDump | Out-Null
if ($LASTEXITCODE -ne 0) { throw "No se pudo verificar el archivo con pg_restore --list." }
& docker exec $containerId rm -f $containerDump

$artifacts = @($dumpPath, $globalsPath)

# 4) Volumenes (modelos entrenados)
foreach ($vol in $Volumes) {
    $existe = & docker volume ls -q --filter "name=^$vol$"
    if (-not $existe) { Write-Warning "El volumen $vol no existe; se omite."; continue }
    $tgzName = "signafree-vol-$vol-$stamp.tgz"
    $tgzPath = Join-Path $backupRoot $tgzName
    & docker run --rm --entrypoint tar -v "${vol}:/data:ro" -v "${backupRoot}:/backup" postgres:16 czf "/backup/$tgzName" -C /data .
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $tgzPath) -or (Get-Item $tgzPath).Length -eq 0) {
        throw "El respaldo del volumen $vol fallo."
    }
    $artifacts += $tgzPath
}

# 5) Checksums de todo
$lineas = foreach ($f in $artifacts) {
    "{0}  {1}" -f (Get-FileHash -Algorithm SHA256 -Path $f).Hash.ToLowerInvariant(), (Split-Path $f -Leaf)
}
Set-Content -Path $sumPath -Value $lineas -Encoding ASCII
$artifacts += $sumPath

# 6) Copias 2 y 3, verificadas por hash
$destinos = @($ExternalBackupDir, $OffsiteBackupDir) | Where-Object { $_ }
if (-not $ExternalBackupDir) { Write-Warning "Sin copia 2: defina SIGNAFREE_EXTERNAL_BACKUP_DIR." }
if (-not $OffsiteBackupDir) { Write-Warning "Sin copia 3: defina SIGNAFREE_OFFSITE_BACKUP_DIR (carpeta sincronizada con la nube)." }
foreach ($dest in $destinos) {
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    foreach ($f in $artifacts) {
        $target = Join-Path $dest (Split-Path $f -Leaf)
        Copy-Item $f -Destination $target -Force
        $h1 = (Get-FileHash -Algorithm SHA256 -Path $f).Hash
        $h2 = (Get-FileHash -Algorithm SHA256 -Path $target).Hash
        if ($h1 -ne $h2) { throw "Copia corrupta en $dest : $(Split-Path $f -Leaf)" }
    }
    Write-Host "Copia verificada en: $dest"
}

# 7) Retencion (local y destinos)
$limite = (Get-Date).AddDays(-$RetentionDays)
foreach ($dir in @($backupRoot) + $destinos) {
    if (Test-Path $dir) {
        Get-ChildItem $dir -File -Filter "signafree-*" |
            Where-Object { $_.LastWriteTime -lt $limite } |
            Remove-Item -Force
    }
}

Write-Host "Respaldo creado: $dumpPath"
Write-Host "Archivos: $($artifacts.Count) | Checksums: $sumPath"