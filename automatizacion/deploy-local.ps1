param(
    [string]$ProjectName = "ci-test-localdeploy",
    [int]$HealthTimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "No se encontró Docker en PATH."
}

if ($ProjectName -notmatch '^ci-test-[a-z0-9-]+$') {
    throw "ProjectName debe comenzar con ci-test- y contener solo minúsculas, números y guiones."
}

$ComposeFile = Join-Path $PSScriptRoot "docker-compose.local.yml"
$StateDirectory = Join-Path $PSScriptRoot "state"
$StateFile = Join-Path $StateDirectory "deployment.json"
$BackupDirectory = Join-Path $PSScriptRoot "backups"
$previousRelease = $null
$newRelease = "release-$([DateTime]::UtcNow.ToString('yyyyMMddHHmmss'))-$([Guid]::NewGuid().ToString('N').Substring(0, 6))"
$backupName = "$newRelease.dump"
$backupPath = Join-Path $BackupDirectory $backupName
$oldReleaseTag = $env:RELEASE_TAG
$deploymentStarted = $false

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
    throw "La API y el frontend no quedaron saludables en $TimeoutSeconds segundos."
}

try {
    if (Test-Path $StateFile) {
        $previousState = Get-Content -Raw -Path $StateFile | ConvertFrom-Json
        $previousRelease = [string]$previousState.currentTag
    }

    Invoke-Compose -ComposeArguments @("config", "--quiet")
    New-Item -ItemType Directory -Path $BackupDirectory -Force | Out-Null
    $env:RELEASE_TAG = $newRelease
    $deploymentStarted = $true
    Invoke-Compose -ComposeArguments @("up", "--detach", "db")

    $databaseReady = $false
    $databaseDeadline = [DateTime]::UtcNow.AddSeconds($HealthTimeoutSeconds)
    while ([DateTime]::UtcNow -lt $databaseDeadline) {
        & docker compose --project-name $ProjectName --file $ComposeFile exec --no-TTY db pg_isready -U postgres -d signafree_ci
        if ($LASTEXITCODE -eq 0) {
            $databaseReady = $true
            break
        }
        Start-Sleep -Seconds 3
    }
    if (-not $databaseReady) {
        throw "PostgreSQL no quedó listo; no se puede crear un respaldo seguro."
    }

    Invoke-Compose -ComposeArguments @("exec", "--no-TTY", "db", "pg_dump", "-U", "postgres", "-d", "signafree_ci", "--format=custom", "--file=/tmp/$backupName")
    Invoke-Compose -ComposeArguments @("cp", "db:/tmp/$backupName", $backupPath)
    if (-not (Test-Path $backupPath) -or (Get-Item $backupPath).Length -eq 0) {
        throw "El respaldo previo no existe o está vacío: $backupPath"
    }

    Invoke-Compose -ComposeArguments @("build", "backend", "web")
    Invoke-Compose -ComposeArguments @("up", "--detach", "--no-build", "backend", "db-permissions", "web")
    Wait-ForHealthyEndpoints -TimeoutSeconds $HealthTimeoutSeconds

    if (-not (Test-Path $StateDirectory)) {
        New-Item -ItemType Directory -Path $StateDirectory | Out-Null
    }
    $newState = [ordered]@{
        projectName = $ProjectName
        currentTag = $newRelease
        previousTag = $previousRelease
        backupFile = $backupPath
        deployedAtUtc = [DateTime]::UtcNow.ToString("o")
    }
    $temporaryState = "$StateFile.tmp"
    $newState | ConvertTo-Json | Set-Content -Path $temporaryState -Encoding UTF8
    Move-Item -Path $temporaryState -Destination $StateFile -Force
    Write-Output "Despliegue aislado saludable: http://127.0.0.1:18080"
    Write-Output "API: http://127.0.0.1:18001/health"
    Write-Output "Respaldo: $backupPath"
    Write-Output "Versión: $newRelease"
}
catch {
    $deploymentError = $_
    if ($deploymentStarted -and $previousRelease) {
        $env:RELEASE_TAG = $previousRelease
        Invoke-Compose -ComposeArguments @("up", "--detach", "--no-build", "backend", "db-permissions", "web")
        Wait-ForHealthyEndpoints -TimeoutSeconds $HealthTimeoutSeconds
        Write-Output "Se revirtió automáticamente a la versión anterior: $previousRelease"
    }
    elseif ($deploymentStarted) {
        Invoke-Compose -ComposeArguments @("stop", "backend", "db-permissions", "web")
    }
    throw $deploymentError
}
finally {
    if ($null -eq $oldReleaseTag) {
        Remove-Item Env:RELEASE_TAG -ErrorAction SilentlyContinue
    }
    else {
        $env:RELEASE_TAG = $oldReleaseTag
    }
}
