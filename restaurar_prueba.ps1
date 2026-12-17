param(
    [string]$Dump = "",
    [string]$ComposeProject = ""
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$inicio = Get-Date
$base = "signafree_restore"

if (-not $Dump) {
    $ult = Get-ChildItem "automatizacion\backups" -Filter "signafree-*.dump" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $ult) { Write-Host "ERROR: no hay respaldos signafree-*.dump" -ForegroundColor Red; exit 1 }
    $Dump = $ult.FullName
}
if (-not (Test-Path $Dump)) { Write-Host "ERROR: no existe $Dump" -ForegroundColor Red; exit 1 }
$archivo = Get-Item $Dump

$ca = @()
if ($ComposeProject) { $ca += @("--project-name", $ComposeProject) }
$salida = @(& docker compose @ca ps -q db)
$codigo = $LASTEXITCODE
$cid = $salida | Select-Object -First 1
if ($codigo -ne 0 -or [string]::IsNullOrWhiteSpace($cid)) { throw "El contenedor PostgreSQL no esta disponible (codigo $codigo)." }
$cid = $cid.Trim()

# Verificacion de integridad del archivo contra su .sha256
$hash = (Get-FileHash -Algorithm SHA256 -Path $archivo.FullName).Hash.ToLowerInvariant()
$sumFile = Join-Path $archivo.DirectoryName ($archivo.BaseName + ".sha256")
$integridad = "sin archivo .sha256 para comparar"
if (Test-Path $sumFile) {
    $linea = Get-Content $sumFile | Where-Object { $_ -match [regex]::Escape($archivo.Name) } | Select-Object -First 1
    if ($linea -and $linea.StartsWith($hash)) { $integridad = "OK (coincide con el .sha256)" }
    else { $integridad = "FALLA (no coincide con el .sha256)" }
}
Write-Host "Archivo: $($archivo.Name) | Integridad: $integridad" -ForegroundColor Cyan
if ($integridad -like "FALLA*") { throw "El respaldo no pasa la verificacion de integridad." }

Write-Host "Restaurando en la base temporal $base (la base real no se toca)" -ForegroundColor Cyan
& docker exec $cid psql -U signafree -d postgres -c "DROP DATABASE IF EXISTS $base WITH (FORCE)"
& docker exec $cid psql -U signafree -d postgres -c "CREATE DATABASE $base"
$tmp = "/tmp/restaurar_prueba.dump"
& docker cp $archivo.FullName "${cid}:$tmp" | Out-Null
$t0 = Get-Date
& docker exec $cid pg_restore -U signafree -d $base --no-owner $tmp
$codigoRestore = $LASTEXITCODE
$segRestore = [math]::Round(((Get-Date) - $t0).TotalSeconds, 2)
& docker exec $cid rm -f $tmp

# Conteo exacto de filas por tabla en ambas bases
$sqlConteos = "SELECT table_name || '=' || (xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', table_schema, table_name), false, true, '')))[1]::text FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name"
$orig = @(& docker exec $cid psql -U signafree -d signafree -t -A -c $sqlConteos)
$rest = @(& docker exec $cid psql -U signafree -d $base -t -A -c $sqlConteos)
$usuOrig = ($orig | Where-Object { $_ -like "usuarios=*" } | Select-Object -First 1) -replace "usuarios=", ""
$usuRest = ($rest | Where-Object { $_ -like "usuarios=*" } | Select-Object -First 1) -replace "usuarios=", ""
$dif = Compare-Object $orig $rest
$difTxt = if ($dif) { ($dif | ForEach-Object { "$($_.SideIndicator) $($_.InputObject)" }) -join "; " } else { "ninguna" }

Write-Host ""
Write-Host "Tablas   -> original: $($orig.Count) | restaurada: $($rest.Count)"
Write-Host "Usuarios -> original: $usuOrig | restaurada: $usuRest"
Write-Host "Diferencias por tabla: $difTxt"
$ok = ($orig.Count -eq $rest.Count) -and ($usuOrig -eq $usuRest) -and ($orig.Count -gt 0)
if ($ok) { Write-Host "RESTAURACION EXITOSA" -ForegroundColor Green } else { Write-Host "ATENCION: revisar diferencias" -ForegroundColor Red }

& docker exec $cid psql -U signafree -d postgres -c "DROP DATABASE IF EXISTS $base WITH (FORCE)"
$fin = Get-Date
$duracion = [math]::Round(($fin - $inicio).TotalSeconds, 2)

$actaDir = Join-Path $PSScriptRoot "docs\continuidad\evidencia"
New-Item -ItemType Directory -Force -Path $actaDir | Out-Null
$acta = Join-Path $actaDir ("acta-restauracion-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".md")
$resultado = if ($ok) { "EXITOSO" } else { "ATENCION" }
@"
# Acta de restauracion

- Inicio (UTC): $($inicio.ToUniversalTime().ToString("o"))
- Fin (UTC): $($fin.ToUniversalTime().ToString("o"))
- Duracion total: $duracion segundos
- Duracion de pg_restore: $segRestore segundos (codigo de salida $codigoRestore)
- Archivo: $($archivo.Name)
- Origen: $($archivo.DirectoryName)
- SHA-256: $hash
- Integridad frente al .sha256: $integridad
- Base temporal usada: $base (eliminada al terminar)
- Tablas originales/restauradas: $($orig.Count)/$($rest.Count)
- Usuarios originales/restaurados: $usuOrig/$usuRest
- Diferencias de filas por tabla: $difTxt
- Resultado: $resultado

Nota: la base original sigue en uso, por lo que tablas como sesiones pueden diferir en pocas filas respecto al momento del respaldo.
"@ | Set-Content -Encoding UTF8 $acta
Write-Host "Acta generada: $acta"