<#
.SYNOPSIS
    Ejecuta toda la verificacion automatica: ruff, mypy y pytest.

.DESCRIPTION
    Levanta PostgreSQL si hace falta, crea y migra la base `eje_turismo_test`
    (nunca toca la base de desarrollo) y corre las tres herramientas.
    Argumentos extra se pasan a pytest:  .\pruebas.ps1 -k album
#>
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$ArgsPytest)

$ErrorActionPreference = "Continue"
Set-Location -LiteralPath $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$Venv = Join-Path $PSScriptRoot ".venv\Scripts"
$TestDb = "eje_turismo_test"

function Write-Paso([string]$Texto) { Write-Host "`n==> $Texto" -ForegroundColor Cyan }
function Stop-ConError([string]$Texto) { Write-Host "`nERROR: $Texto" -ForegroundColor Red; exit 1 }

if (-not (Test-Path (Join-Path $Venv "python.exe"))) { Stop-ConError "No existe .venv (uv sync)." }
if (-not (Test-Path ".env")) { Stop-ConError "Falta el archivo .env." }

# Credenciales de PostgreSQL desde .env (sin mostrarlas)
$vars = @{}
Get-Content ".env" | Where-Object { $_ -match "^\s*([A-Z_]+)\s*=\s*(.*)\s*$" } |
    ForEach-Object { $vars[$Matches[1]] = $Matches[2].Trim('"').Trim("'") }
$usuario = $vars["POSTGRES_USER"]; $clave = $vars["POSTGRES_PASSWORD"]
if (-not $usuario) { Stop-ConError "Define POSTGRES_USER y POSTGRES_PASSWORD en .env." }
$urlPruebas = "postgresql+asyncpg://${usuario}:${clave}@localhost:5433/$TestDb"

$respaldo = @{ DATABASE_URL = $env:DATABASE_URL; TEST_DATABASE_URL = $env:TEST_DATABASE_URL }
$fallos = @()
try {
    Write-Paso "Preparando la base de pruebas ($TestDb)"
    $null = docker info 2>&1
    if ($LASTEXITCODE -ne 0) { Stop-ConError "Docker no esta corriendo." }
    docker compose up -d db 2>&1 | Out-Null
    $dbId = (docker compose ps -q db).Trim()
    for ($i = 0; $i -lt 40; $i++) {
        if ((docker inspect -f "{{.State.Health.Status}}" $dbId).Trim() -eq "healthy") { break }
        Start-Sleep -Seconds 1
    }
    $existe = docker exec $dbId psql -U $usuario -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$TestDb'"
    if ("$existe".Trim() -ne "1") {
        docker exec $dbId createdb -U $usuario $TestDb
        if ($LASTEXITCODE -ne 0) { Stop-ConError "No se pudo crear la base $TestDb." }
    }
    $env:DATABASE_URL = $urlPruebas
    & (Join-Path $Venv "alembic.exe") upgrade head 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { Stop-ConError "Fallaron las migraciones de la base de pruebas." }
    Remove-Item Env:DATABASE_URL
    $env:TEST_DATABASE_URL = $urlPruebas

    Write-Paso "ruff"
    & (Join-Path $Venv "ruff.exe") check app tests
    if ($LASTEXITCODE -ne 0) { $fallos += "ruff" }

    Write-Paso "mypy"
    & (Join-Path $Venv "mypy.exe") app tests
    if ($LASTEXITCODE -ne 0) { $fallos += "mypy" }

    Write-Paso "pytest"
    & (Join-Path $Venv "pytest.exe") -q @ArgsPytest
    if ($LASTEXITCODE -ne 0) { $fallos += "pytest" }
}
finally {
    foreach ($k in $respaldo.Keys) {
        if ($null -eq $respaldo[$k]) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }
        else { Set-Item "Env:$k" $respaldo[$k] }
    }
}

Write-Host ""
if ($fallos.Count -eq 0) {
    Write-Host "TODO OK: ruff, mypy y pytest pasaron." -ForegroundColor Green
    exit 0
}
Write-Host ("FALLARON: " + ($fallos -join ", ")) -ForegroundColor Red
exit 1
