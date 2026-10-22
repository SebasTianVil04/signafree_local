param(
    [string]$ProjectName = ""
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "No se encontró Docker en PATH."
}

if ([string]::IsNullOrWhiteSpace($ProjectName)) {
    $ProjectName = "ci-test-$([DateTime]::UtcNow.ToString('yyyyMMddHHmmss'))-$([Guid]::NewGuid().ToString('N').Substring(0, 6))"
}

if ($ProjectName -notmatch '^ci-test-[a-z0-9-]+$') {
    throw "ProjectName debe comenzar con ci-test- y contener solo minúsculas, números y guiones."
}

$ComposeFile = Join-Path $PSScriptRoot "docker-compose.ci.yml"
$servicesStarted = $false
$oldReleaseTag = $env:RELEASE_TAG
$env:RELEASE_TAG = $ProjectName

function Invoke-Compose {
    param([string[]]$ComposeArguments)
    & docker compose --project-name $ProjectName --file $ComposeFile @ComposeArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Falló docker compose $($ComposeArguments -join ' ') con código $LASTEXITCODE."
    }
}

try {
    Invoke-Compose -ComposeArguments @("config", "--quiet")
    Invoke-Compose -ComposeArguments @("build", "--parallel", "backend", "backend-tests", "web", "frontend-tests")
    $servicesStarted = $true
    Invoke-Compose -ComposeArguments @("up", "--detach", "db", "backend", "web")
    Invoke-Compose -ComposeArguments @("run", "--name", "$ProjectName-backend-tests", "backend-tests")
    Invoke-Compose -ComposeArguments @("run", "--name", "$ProjectName-frontend-tests", "frontend-tests")
    Write-Output "CI local completado. Proyecto aislado: $ProjectName"
}
finally {
    if ($servicesStarted) {
        Invoke-Compose -ComposeArguments @("stop", "db", "backend", "db-permissions", "web")
    }
    if ($null -eq $oldReleaseTag) {
        Remove-Item Env:RELEASE_TAG -ErrorAction SilentlyContinue
    }
    else {
        $env:RELEASE_TAG = $oldReleaseTag
    }
}
