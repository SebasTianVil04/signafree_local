param([string]$Proyecto = "signafree-local")

$ts = Get-Date -Format "yyyyMMdd_HHmmss"
$dir = "docs\capacidad\evidencias"
New-Item -ItemType Directory -Force $dir | Out-Null
$out = "$dir\fase0_$ts.txt"
$db = "$Proyecto-db-1"
$be = "$Proyecto-backend-1"

& {
    "== FECHA =="
    Get-Date | Out-String

    "== HOST =="
    $cs = Get-CimInstance Win32_ComputerSystem
    $cpu = Get-CimInstance Win32_Processor
    "CPU: $($cpu.Name) | nucleos: $($cpu.NumberOfCores) | logicos: $($cpu.NumberOfLogicalProcessors)"
    "RAM_GB: $([math]::Round($cs.TotalPhysicalMemory / 1GB, 1))"
    $d = Get-PSDrive C
    $usado = [math]::Round($d.Used / 1GB, 1)
    $libre = [math]::Round($d.Free / 1GB, 1)
    $pct = [math]::Round(100 * $d.Used / ($d.Used + $d.Free), 1)
    "Disco C: usado_GB=$usado libre_GB=$libre uso_pct=$pct"

    "== WSL (.wslconfig) =="
    $wsl = Join-Path $env:USERPROFILE ".wslconfig"
    if (Test-Path $wsl) { Get-Content $wsl } else { ".wslconfig no existe" }

    "== DOCKER =="
    docker version --format "Servidor: {{.Server.Version}}"
    docker compose version
    docker info --format "CPUs={{.NCPU}} MemTotal={{.MemTotal}}"

    "== SERVICIOS =="
    docker compose -p $Proyecto ps -a
    docker compose -p $Proyecto config --services

    "== CONSUMO (3 muestras) =="
    1..3 | ForEach-Object {
        docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.NetIO}}"
        Start-Sleep -Seconds 5
    }

    "== PROCESOS DEL BACKEND =="
    docker top $be

    "== DISCO DE DOCKER =="
    docker system df

    "== POSTGRESQL (conexiones, maximo, tamano) =="
    $sql = "select count(*) as conexiones_actuales from pg_stat_activity; show max_connections; select pg_size_pretty(pg_database_size(current_database()));"
    $sql | docker exec -i $db sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB -At' 2>&1

    "== PETICIONES AL BACKEND (ultima hora, lineas de log) =="
    (docker compose -p $Proyecto logs --since 1h backend | Measure-Object -Line).Lines

    "== PICO DE PETICIONES POR MINUTO (24 h, hora UTC) =="
    docker compose -p $Proyecto logs -t --since 24h backend | Select-String -Pattern '(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}).*"(GET|POST|PUT|DELETE|PATCH) ' | ForEach-Object { $_.Matches[0].Groups[1].Value } | Group-Object | Sort-Object Count -Descending | Select-Object -First 5 Name, Count | Format-Table | Out-String
} *>&1 | Tee-Object -FilePath $out

Write-Host "Evidencia guardada en $out"