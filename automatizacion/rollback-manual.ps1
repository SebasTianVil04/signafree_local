param(
    [string]$ReleaseTag = "",
    [int]$HealthTimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "No se encontró Docker en PATH."
}

$ComposeFile = Join-Path $PSScriptRoot "docker-compose.local.yml"
$StateFile = Join-Path $PSScriptRoot "state\deployment.json"

if (-not (Test-Path $StateFile)) {
    throw "No hay estado de despliegue. Ejecuta primero deploy-local.ps1."
}

$state = Get-Content -Raw -Path $StateFile | ConvertFrom-Json
if ([string]::IsNullOrWhiteSpace($ReleaseTag)) {
    $ReleaseTag = [string]$state.previousTag
}
if ([string]::IsNullOrWhiteSpace($ReleaseTag)) {
    throw "No existe una versión anterior registrada. Especifica -ReleaseTag con una etiqueta existente."
}
if ($ReleaseTag -notmatch '^[a-z0-9-]+$') {
    throw "ReleaseTag solo puede contener minúsculas, números y guiones."
}

$ProjectName = [string]$state.projectName
if ($ProjectName -notmatch '^ci-test-[a-z0-9-]+$') {
    throw "El estado debe apuntar a un proyecto aislado cuyo nombre comience con ci-test-."
}
$oldReleaseTag = $env:RELEASE_TAG

function Invoke-Compose {
    param([string[]]$ComposeArguments)
    & docker compose --project-name $ProjectName --file $ComposeFile @ComposeArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Falló docker compose $($ComposeArguments -join ' ') con código $LASTEXITCODE."
    }
}

function Wait-ForHealthyEndpoints {
    param([int]$TimeoutSeconds)
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        $apiHealthy = $false
        $webHealthy = $false
        try {
            $apiResponse = Invoke-WebRequest -Uri "http://127.0.0.1:18001/health" -UseBasicParsing -TimeoutSec 4
            $apiHealthy = $apiResponse.StatusCode -eq 200 -and $apiResponse.Content -match '"estado"\s*:\s*"saludable"'
        }
        catch {
            $apiHealthy = $false
        }
        try {
            $webResponse = Invoke-WebRequest -Uri "http://127.0.0.1:18080/" -UseBasicParsing -TimeoutSec 4
            $webHealthy = $webResponse.StatusCode -eq 200
        }
        catch {
            $webHealthy = $false
        }
        if ($apiHealthy -and $webHealthy) {
            return
        }
        Start-Sleep -Seconds 3
    }
    throw "La versión restaurada no quedó saludable en $TimeoutSeconds segundos."
}

try {
    $env:RELEASE_TAG = $ReleaseTag
    Invoke-Compose -ComposeArguments @("up", "--detach", "--no-build", "backend", "db-permissions", "web")
    Wait-ForHealthyEndpoints -TimeoutSeconds $HealthTimeoutSeconds
    $previousCurrentTag = [string]$state.currentTag
    $state.currentTag = $ReleaseTag
    $state.previousTag = $previousCurrentTag
    $state.deployedAtUtc = [DateTime]::UtcNow.ToString("o")
    $temporaryState = "$StateFile.tmp"
    $state | ConvertTo-Json | Set-Content -Path $temporaryState -Encoding UTF8
    Move-Item -Path $temporaryState -Destination $StateFile -Force
    Write-Output "Rollback de aplicación completado: $ReleaseTag"
    Write-Output "La base de datos no se restauró; el respaldo permanece en $($state.backupFile)."
}
finally {
    if ($null -eq $oldReleaseTag) {
        Remove-Item Env:RELEASE_TAG -ErrorAction SilentlyContinue
    }
    else {
        $env:RELEASE_TAG = $oldReleaseTag
    }
}
