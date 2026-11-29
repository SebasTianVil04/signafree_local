param()
Set-Location $PSScriptRoot
$inicio = Get-Date
$ultimo = Get-ChildItem backups -Filter "respaldo_*.sql" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $ultimo) {
    Write-Host "ERROR: no hay respaldos en la carpeta backups" -ForegroundColor Red
    exit 1
}
$ruta = "backups\" + $ultimo.Name
Write-Host "Restaurando $($ultimo.Name) en la base temporal signafree_restore" -ForegroundColor Cyan
docker compose exec -T db psql -U signafree -d postgres -c "DROP DATABASE IF EXISTS signafree_restore"
docker compose exec -T db psql -U signafree -d postgres -c "CREATE DATABASE signafree_restore"
cmd /c "docker compose exec -T db psql -U signafree -d signafree_restore -q < $ruta"
$sqlTablas = "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"
$sqlUsuarios = "SELECT count(*) FROM usuarios"
$tablasOrig = (docker compose exec -T db psql -U signafree -d signafree -t -A -c $sqlTablas).Trim()
$tablasRest = (docker compose exec -T db psql -U signafree -d signafree_restore -t -A -c $sqlTablas).Trim()
$usuOrig = (docker compose exec -T db psql -U signafree -d signafree -t -A -c $sqlUsuarios).Trim()
$usuRest = (docker compose exec -T db psql -U signafree -d signafree_restore -t -A -c $sqlUsuarios).Trim()
Write-Host ""
Write-Host "Tablas   -> original: $tablasOrig | restaurada: $tablasRest"
Write-Host "Usuarios -> original: $usuOrig | restaurada: $usuRest"
if ($tablasOrig -eq $tablasRest -and $usuOrig -eq $usuRest) {
    Write-Host "RESTAURACION EXITOSA: los conteos coinciden" -ForegroundColor Green
} else {
    Write-Host "ATENCION: los conteos no coinciden" -ForegroundColor Red
}
docker compose exec -T db psql -U signafree -d postgres -c "DROP DATABASE signafree_restore"
$fin = Get-Date
$duracion = [math]::Round(($fin - $inicio).TotalSeconds, 2)
$checksum = (Get-FileHash -Algorithm SHA256 -Path $ruta).Hash.ToLowerInvariant()
$actaDir = Join-Path $PSScriptRoot "docs\continuidad\evidencia"
New-Item -ItemType Directory -Force -Path $actaDir | Out-Null
$acta = Join-Path $actaDir ("acta-restauracion-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".md")
@"
# Acta de restauración

- Inicio: $($inicio.ToUniversalTime().ToString("o"))
- Fin: $($fin.ToUniversalTime().ToString("o"))
- Duración: $duracion segundos
- Archivo: $($ultimo.Name)
- SHA-256: $checksum
- Tablas originales/restauradas: $tablasOrig/$tablasRest
- Usuarios originales/restaurados: $usuOrig/$usuRest
- Resultado: $(if ($tablasOrig -eq $tablasRest -and $usuOrig -eq $usuRest) { "EXITOSO" } else { "ATENCION" })
"@ | Set-Content -Encoding UTF8 $acta
Write-Host "Acta generada: $acta"
