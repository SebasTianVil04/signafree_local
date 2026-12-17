<#
  demo-clase.ps1 - Utilidades para la demostracion de SignaFree y su monitoreo.

  Uso (desde cualquier carpeta del repositorio):
    powershell -ExecutionPolicy Bypass -File .\scripts\demo\demo-clase.ps1 <Accion> [opciones]

  Acciones:
    Links      Muestra los enlaces de la aplicacion y del monitoreo.
    Iniciar    Levanta la aplicacion y el monitoreo y espera a que el backend este healthy.
    Estado     Foto rapida: contenedores, /health, targets de Prometheus y alertas activas.
    Vivo       Monitor en vivo (cada 2 s). Ctrl+C para salir.
    Tumbar     Simula una caida del backend y mide cuanto tarda en recuperarse.
               -Parar   usa 'docker compose stop' (parada manual) en vez de matar el proceso.
    Vigilante  Supervisor: si el servicio cae o queda unhealthy, lo recupera. Ctrl+C para salir.

  Opciones:
    -Servicio  Servicio de docker compose a vigilar o tumbar (por defecto: backend).
#>
param(
  [Parameter(Position = 0)]
  [ValidateSet('Links', 'Iniciar', 'Estado', 'Vivo', 'Tumbar', 'Vigilante')]
  [string]$Accion = 'Links',
  [string]$Servicio = 'backend',
  [switch]$Parar
)

$ErrorActionPreference = 'Continue'

# Ir a la raiz del repositorio (donde esta docker-compose.yml)
$Raiz = $null
try { $Raiz = (git -C $PSScriptRoot rev-parse --show-toplevel 2>$null) } catch { }
if (-not $Raiz) { $Raiz = (Get-Location).Path }
$Raiz = $Raiz -replace '/', '\'
Set-Location $Raiz

$UrlSalud = 'http://127.0.0.1:8080/health'
$UrlProm = 'http://127.0.0.1:19090'

# ---------- Funciones auxiliares ----------
function Cid($svc) {
  $r = @(docker compose ps -a -q $svc 2>$null)
  if ($r.Count -gt 0 -and $r[0]) { return $r[0].Trim() }
  return $null
}

function EstadoCont($svc) {
  $id = Cid $svc
  if (-not $id) { return 'sin-contenedor' }
  $s = docker inspect -f '{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}-{{end}}' $id 2>$null
  if (-not $s) { return 'desconocido' }
  $p = ($s | Select-Object -First 1) -split '\|'
  if ($p.Count -lt 2 -or $p[1] -eq '-') { return $p[0] }
  return ('{0}/{1}' -f $p[0], $p[1])
}

function CodigoHttp($url) {
  $c = curl.exe -s -o NUL -m 3 -w '%{http_code}' $url
  if (-not $c) { return '000' }
  return $c
}

function EstadoAlerta($nombre) {
  $r = curl.exe -s -m 3 "$UrlProm/api/v1/alerts"
  if (-not $r) { return 'sin-prometheus' }
  try {
    $a = @(($r | ConvertFrom-Json).data.alerts | Where-Object { $_.labels.alertname -eq $nombre })
  } catch { return 'error' }
  if ($a.Count -gt 0) { return $a[0].state }
  return 'inactiva'
}

function Mostrar-Links {
  Write-Host ''
  Write-Host '== Enlaces ==' -ForegroundColor Cyan
  Write-Host 'Aplicacion (frontend)      http://localhost:8080'
  Write-Host 'Login                      http://localhost:8080/login'
  Write-Host 'Salud de la API            http://127.0.0.1:8080/health'
  Write-Host 'Prometheus - targets       http://127.0.0.1:19090/targets'
  Write-Host 'Prometheus - alertas       http://127.0.0.1:19090/alerts'
  Write-Host 'Alertmanager               http://127.0.0.1:19093'
  Write-Host 'Grafana (usuario admin)    http://127.0.0.1:13000'
  Write-Host 'Repositorio / PR           https://github.com/SebasTianVil04/signafree_local/pull/19'
  Write-Host 'Buzon de alertas           (abre tu URL de webhook.site)'
}

function Mostrar-Estado {
  Write-Host ''
  Write-Host '== Contenedores ==' -ForegroundColor Cyan
  docker ps -a --filter 'name=signafree-local' --filter 'name=mon-' --format 'table {{.Names}}\t{{.Status}}'
  Write-Host ''
  $c = CodigoHttp $UrlSalud
  $col = 'Green'
  if ($c -ne '200') { $col = 'Red' }
  Write-Host ("/health (via Caddy): HTTP {0}" -f $c) -ForegroundColor $col
  $r = curl.exe -s -m 3 "$UrlProm/api/v1/targets"
  if ($r) {
    try {
      $t = @(($r | ConvertFrom-Json).data.activeTargets)
      $up = @($t | Where-Object { $_.health -eq 'up' }).Count
      Write-Host ("Prometheus targets: {0}/{1} up" -f $up, $t.Count)
      $t | Where-Object { $_.health -ne 'up' } | ForEach-Object { Write-Host ("  DOWN: {0}" -f $_.labels.job) -ForegroundColor Red }
    } catch { Write-Host 'Prometheus: respuesta no valida' -ForegroundColor Red }
  } else {
    Write-Host 'Prometheus: sin respuesta' -ForegroundColor Red
  }
  $ra = curl.exe -s -m 3 "$UrlProm/api/v1/alerts"
  if ($ra) {
    try {
      $al = @(($ra | ConvertFrom-Json).data.alerts)
      if ($al.Count -eq 0) {
        Write-Host 'Alertas activas: ninguna' -ForegroundColor Green
      } else {
        $al | ForEach-Object { Write-Host ("Alerta {0}: {1}" -f $_.labels.alertname, $_.state) -ForegroundColor Yellow }
      }
    } catch { }
  }
}

function Crash-Interno($id) {
  # Termina el proceso uvicorn DENTRO del contenedor (como si el servicio se hubiera caido).
  $sh = @'
me=$$
n=0
for d in /proc/[0-9]*; do
  p=${d#/proc/}
  [ "$p" -gt 1 ] || continue
  [ "$p" != "$me" ] || continue
  if tr '\0' ' ' < "$d/cmdline" 2>/dev/null | grep -q 'uvicorn app.main'; then
    kill -9 "$p" 2>/dev/null && n=$((n+1))
  fi
done
echo "procesos terminados: $n"
'@
  $tmp = Join-Path $env:TEMP 'crash-signafree.sh'
  [IO.File]::WriteAllText($tmp, ($sh -replace "`r`n", "`n"), (New-Object System.Text.UTF8Encoding $false))
  docker cp $tmp ("{0}:/tmp/crash-signafree.sh" -f $id) | Out-Null
  docker exec $id sh /tmp/crash-signafree.sh 2>$null | Out-Null
}

# ---------- Acciones ----------
switch ($Accion) {

  'Links' { Mostrar-Links }

  'Iniciar' {
    Write-Host 'Levantando la aplicacion...' -ForegroundColor Cyan
    docker compose up -d
    Write-Host 'Levantando el monitoreo...' -ForegroundColor Cyan
    docker compose -f monitoreo\docker-compose.monitoring.yml --env-file .env.monitoring up -d
    Write-Host 'Esperando a que el backend este healthy (max 150 s)...'
    $t0 = Get-Date
    do {
      Start-Sleep 3
      $e = EstadoCont 'backend'
    } until (($e -eq 'running/healthy') -or (((Get-Date) - $t0).TotalSeconds -gt 150))
    Write-Host ("backend = {0} ({1:N0} s)" -f $e, ((Get-Date) - $t0).TotalSeconds)
    Mostrar-Estado
    Mostrar-Links
  }

  'Estado' {
    Mostrar-Estado
  }

  'Vivo' {
    Write-Host 'Monitor en vivo (Ctrl+C para salir). Se actualiza cada 2 s.' -ForegroundColor Cyan
    $caida = $null
    while ($true) {
      $e = EstadoCont $Servicio
      $c = CodigoHttp $UrlSalud
      $al = EstadoAlerta 'APIcaida'
      $ok = ($c -eq '200')
      $extra = ''
      if (-not $ok) {
        if (-not $caida) { $caida = Get-Date }
        $extra = ('CAIDO hace {0:N0} s' -f ((Get-Date) - $caida).TotalSeconds)
      } elseif ($caida) {
        $dur = ((Get-Date) - $caida).TotalSeconds
        Write-Host ('>>> SERVICIO RECUPERADO. Tiempo sin servicio: {0:N0} s' -f $dur) -ForegroundColor Green
        $caida = $null
      }
      $col = 'Green'
      if (-not $ok) { $col = 'Red' }
      Write-Host ('{0:HH:mm:ss}  {1}={2,-18} /health={3}  APIcaida={4,-13} {5}' -f (Get-Date), $Servicio, $e, $c, $al, $extra) -ForegroundColor $col
      Start-Sleep 2
    }
  }

  'Tumbar' {
    $id = Cid $Servicio
    if (-not $id) {
      Write-Host ("No existe el contenedor de {0}." -f $Servicio) -ForegroundColor Red
      break
    }
    $rc0 = docker inspect -f '{{.RestartCount}}' $id
    $ini0 = docker inspect -f '{{.State.StartedAt}}' $id
    $t0 = Get-Date
    $limite = 150
    if ($Parar) {
      Write-Host ('[{0:HH:mm:ss}] docker compose stop {1}  (parada manual: Docker no lo reinicia; lo hace el Vigilante si esta activo)' -f $t0, $Servicio) -ForegroundColor Yellow
      docker compose stop $Servicio | Out-Null
      $limite = 60
    } else {
      Write-Host ('[{0:HH:mm:ss}] Simulando caida: se termina el proceso de {1} dentro del contenedor' -f $t0, $Servicio) -ForegroundColor Yellow
      Crash-Interno $id
      Start-Sleep 3
      $ini1 = docker inspect -f '{{.State.StartedAt}}' $id
      $est = docker inspect -f '{{.State.Status}}' $id
      if (($est -eq 'running') -and ($ini1 -eq $ini0)) {
        Write-Host 'No se pudo terminar el proceso desde dentro; se usa docker kill.' -ForegroundColor Yellow
        docker kill $id | Out-Null
      }
    }
    do {
      Start-Sleep 2
      $e = EstadoCont $Servicio
      $seg = ((Get-Date) - $t0).TotalSeconds
      Write-Host ('[{0:HH:mm:ss}] {1} = {2}' -f (Get-Date), $Servicio, $e)
    } until (($e -eq 'running/healthy') -or ($seg -gt $limite))
    $seg = [math]::Round(((Get-Date) - $t0).TotalSeconds)
    $rc1 = docker inspect -f '{{.RestartCount}}' $id
    if ($e -eq 'running/healthy') {
      Write-Host ('RECUPERADO: {0} volvio a healthy {1} s despues de la caida.' -f $Servicio, $seg) -ForegroundColor Green
      if ([int]$rc1 -gt [int]$rc0) {
        Write-Host ('Lo reinicio Docker automaticamente (RestartCount {0} -> {1}).' -f $rc0, $rc1) -ForegroundColor Green
      } else {
        Write-Host 'Lo recupero el Vigilante (o un inicio manual): Docker no lo reinicio solo.' -ForegroundColor Yellow
      }
    } else {
      Write-Host ('NO se recupero en {0} s (estado: {1}).' -f $seg, $e) -ForegroundColor Red
      Write-Host ('Para levantarlo ahora: docker compose start {0}   (o deja corriendo el Vigilante).' -f $Servicio)
    }
  }

  'Vigilante' {
    $log = Join-Path $env:TEMP 'signafree-vigilante.log'
    Write-Host ('Vigilante activo sobre "{0}". Revisa cada 3 s; recupera tras 2 fallos seguidos. Ctrl+C para salir.' -f $Servicio) -ForegroundColor Cyan
    Write-Host ('Registro de eventos: {0}' -f $log)
    $fallos = 0
    while ($true) {
      $e = EstadoCont $Servicio
      $malo = ($e -eq 'sin-contenedor') -or ($e -like 'exited*') -or ($e -like 'dead*') -or ($e -like 'created*') -or ($e -like '*unhealthy*')
      if ($malo) { $fallos++ } else { $fallos = 0 }
      if ($fallos -ge 2) {
        $msg = ('[{0:HH:mm:ss}] Vigilante: {1} esta en estado "{2}". Recuperando...' -f (Get-Date), $Servicio, $e)
        Write-Host $msg -ForegroundColor Yellow
        Add-Content -Path $log -Value $msg
        if ($e -like '*unhealthy*') {
          docker compose restart $Servicio | Out-Null
        } else {
          docker compose up -d $Servicio | Out-Null
        }
        $fallos = 0
      }
      Start-Sleep 3
    }
  }
}