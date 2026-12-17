<#
  probar-alerta.ps1 - Simula una caida SOSTENIDA del backend para ver la alerta APIcaida
  pasar de pending -> firing -> resolved, y comprobar Alertmanager + webhook.

  Uso:
    powershell -ExecutionPolicy Bypass -File .\scripts\demo\probar-alerta.ps1
#>
param(
  [string]$Servicio = 'backend'
)

$ErrorActionPreference = 'Continue'

# Ir a la raiz del repositorio (donde esta docker-compose.yml)
$Raiz = $null
try { $Raiz = (git -C $PSScriptRoot rev-parse --show-toplevel 2>$null) } catch { }
if (-not $Raiz) { $Raiz = (Get-Location).Path }
$Raiz = $Raiz -replace '/', '\'
Set-Location $Raiz

$api = 'http://127.0.0.1:19090/api/v1/alerts'
$nombreAlerta = 'APIcaida'

function Estado($n) {
  $r = curl.exe -s --max-time 5 $api
  if (-not $r) { return 'SIN-RESPUESTA' }
  try {
    $a = @(($r | ConvertFrom-Json).data.alerts | Where-Object { $_.labels.alertname -eq $n })
  } catch { return 'error' }
  if ($a.Count -gt 0) { return $a[0].state }
  return 'inactiva'
}

$actual = Estado $nombreAlerta
if ($actual -ne 'inactiva') {
  Write-Host ("Prometheus no responde o ya hay una alerta activa (estado: {0}). Detente." -f $actual) -ForegroundColor Red
  return
}

Write-Host ("Simulando caida sostenida de '{0}' con 'docker compose stop'..." -f $Servicio) -ForegroundColor Cyan
Write-Host 'Docker NO lo reinicia (stop es manual); lo levantaremos a mano cuando pulses Enter.' -ForegroundColor Cyan
Write-Host ''

$t0 = Get-Date
docker compose stop $Servicio | Out-Null
Write-Host ("[{0:HH:mm:ss}] Backend detenido" -f $t0)

do {
  Start-Sleep 5
  $e = Estado $nombreAlerta
  Write-Host ("[{0:HH:mm:ss}] APIcaida = {1}" -f (Get-Date), $e)
} until ($e -eq 'firing' -or $e -eq 'SIN-RESPUESTA' -or ((Get-Date) - $t0).TotalSeconds -gt 300)

$det = [math]::Round(((Get-Date) - $t0).TotalSeconds)
if ($e -eq 'firing') {
  Write-Host ("DETECCION (stop -> firing): {0} s" -f $det) -ForegroundColor Green
  Write-Host 'Captura AHORA: Prometheus /alerts, Alertmanager (127.0.0.1:19093) y el webhook (firing).' -ForegroundColor Yellow
} else {
  Write-Host ("No se alcanzo 'firing' en {0} s (estado: {1})." -f $det, $e) -ForegroundColor Red
  Write-Host 'Revisa la regla APIcaida en monitoreo/prometheus/ y el receiver de Alertmanager.' -ForegroundColor Red
}

Read-Host "Pulsa Enter para levantar el backend"

$t1 = Get-Date
docker compose start $Servicio | Out-Null
$h = ''
do {
  Start-Sleep 3
  $h = docker inspect -f '{{.State.Health.Status}}' signafree-local-backend-1 2>$null
} until ($h -eq 'healthy' -or ((Get-Date) - $t1).TotalSeconds -gt 180)
$tH = [math]::Round(((Get-Date) - $t1).TotalSeconds)

do {
  Start-Sleep 3
  $e = Estado $nombreAlerta
} until ($e -eq 'inactiva' -or ((Get-Date) - $t1).TotalSeconds -gt 300)
$tR = [math]::Round(((Get-Date) - $t1).TotalSeconds)

Write-Host ("RECUPERACION: backend healthy a los {0} s; alerta resuelta a los {1} s" -f $tH, $tR) -ForegroundColor Green
Write-Host 'Captura ahora el mensaje resolved del webhook (llega unos 10 s despues).' -ForegroundColor Yellow