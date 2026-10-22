Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force -Path backups | Out-Null
$nombre = "respaldo_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".sql"
$ruta = "backups\" + $nombre
cmd /c "docker compose exec -T db pg_dump -U signafree --clean --if-exists signafree > $ruta"
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $ruta) -or (Get-Item $ruta).Length -eq 0) {
    if (Test-Path $ruta) { Remove-Item $ruta }
    Write-Host "ERROR: el respaldo fallo" -ForegroundColor Red
    exit 1
}
Get-ChildItem backups -Filter "respaldo_*.sql" |
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-7) } |
    Remove-Item
$tam = [math]::Round((Get-Item $ruta).Length / 1KB, 1)
Write-Host "Respaldo creado: $ruta ($tam KB)" -ForegroundColor Green
Write-Host "Respaldos conservados (ultimos 7 dias):"
Get-ChildItem backups -Filter "respaldo_*.sql" | Sort-Object LastWriteTime | Format-Table Name, Length, LastWriteTime -AutoSize
