Set-Location $PSScriptRoot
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
