<#
.SYNOPSIS
    Arranca todo Eje Turismo con un solo comando.

.DESCRIPTION
    1. Comprueba Docker, el entorno virtual y la configuracion (.env).
    2. Levanta PostgreSQL (docker compose) y espera a que este sano.
    3. Aplica migraciones (alembic upgrade head).
    4. Detiene instancias anteriores de ESTE proyecto (uvicorn) y libera el puerto.
    5. Abre el tunel HTTPS (ngrok o, si no esta, cloudflared) hacia el puerto de la app.
    6. Arranca la app, espera /health y registra los 3 webhooks con la URL del tunel.
    7. Muestra los logs en esta misma ventana. Ctrl+C detiene app y tunel.

    No hace falta editar WEBHOOK_BASE_URL en .env: se toma del tunel en cada arranque.

.EXAMPLE
    .\iniciar.ps1
    .\iniciar.ps1 -Puerto 8020 -Tunel cloudflared -Recargar
#>
[CmdletBinding()]
param(
    # Puerto local de la app. Por defecto 8010 para no chocar con otros proyectos en 8000.
    [int]$Puerto = 8010,
    # auto = ngrok si esta instalado; si no, cloudflared.
    [ValidateSet("auto", "ngrok", "cloudflared")]
    [string]$Tunel = "auto",
    # Reinicia la app al guardar cambios en el codigo (modo desarrollo).
    [switch]$Recargar
)

# "Continue": en PowerShell 5.1 el stderr de programas externos (docker, alembic) no debe
# abortar el script; los fallos se detectan con $LASTEXITCODE.
$ErrorActionPreference = "Continue"
Set-Location -LiteralPath $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"

$Venv = Join-Path $PSScriptRoot ".venv\Scripts"
$Python = Join-Path $Venv "python.exe"
$Alembic = Join-Path $Venv "alembic.exe"
$Uvicorn = Join-Path $Venv "uvicorn.exe"
$LogDir = Join-Path $PSScriptRoot ".logs"
$EnvBackup = @{
    WEBHOOK_BASE_URL = $env:WEBHOOK_BASE_URL
    AUTO_SET_WEBHOOK = $env:AUTO_SET_WEBHOOK
    DATABASE_URL     = $env:DATABASE_URL
}

function Write-Paso([string]$Texto) { Write-Host "`n==> $Texto" -ForegroundColor Cyan }
function Write-Ok([string]$Texto) { Write-Host "    $Texto" -ForegroundColor Green }
function Write-Aviso([string]$Texto) { Write-Host "    $Texto" -ForegroundColor Yellow }
function Stop-ConError([string]$Texto) {
    Write-Host "`nERROR: $Texto" -ForegroundColor Red
    exit 1
}

function Get-ProcesoEnPuerto([int]$NumeroPuerto) {
    Get-NetTCPConnection -LocalPort $NumeroPuerto -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object { Get-CimInstance Win32_Process -Filter "ProcessId=$_" }
}

function Stop-UvicornDeEsteProyecto {
    $ruta = [Regex]::Escape($PSScriptRoot)
    $procesos = Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -match "uvicorn" -and $_.CommandLine -match $ruta }
    foreach ($p in $procesos) {
        # Detener tambien a sus hijos (proceso de recarga de uvicorn)
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.ProcessId)" |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    }
    return @($procesos).Count
}

function Find-Ejecutable([string]$Nombre, [string[]]$Alternativas) {
    $cmd = Get-Command $Nombre -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($ruta in $Alternativas) { if (Test-Path $ruta) { return $ruta } }
    return $null
}

function Start-TunelNgrok([string]$Exe) {
    $previos = Get-Process ngrok -ErrorAction SilentlyContinue
    if ($previos) {
        Write-Aviso "Se detiene un ngrok que ya estaba abierto (solo se permite una sesion)."
        $previos | Stop-Process -Force
        Start-Sleep -Seconds 1
    }
    $log = Join-Path $LogDir "ngrok.log"
    $proc = Start-Process -FilePath $Exe -ArgumentList "http 127.0.0.1:$Puerto --log `"$log`"" `
        -WindowStyle Hidden -PassThru
    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Milliseconds 700
        if ($proc.HasExited) { break }
        try {
            $api = Invoke-RestMethod -Uri "http://127.0.0.1:4040/api/tunnels" -TimeoutSec 2
            $url = ($api.tunnels | Where-Object { $_.public_url -like "https://*" } |
                Select-Object -First 1).public_url
            if ($url) { return @{ Proceso = $proc; Url = $url.TrimEnd("/") } }
        } catch { }
    }
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
    $sinRed = (Test-Path $log) -and (Select-String -Path $log -Pattern "no such host|dial tcp" -Quiet)
    if ($sinRed) {
        Stop-ConError ("ngrok no pudo conectarse a sus servidores: parece que no hay internet o " +
            "el DNS no responde. Revisa tu conexion (Wi-Fi, VPN, proxy) y vuelve a ejecutar " +
            ".\iniciar.bat. Detalle: $log")
    }
    Stop-ConError ("ngrok no entrego una URL publica. Revisa $log " +
        "(token: ngrok config add-authtoken <TOKEN>).")
}

function Start-TunelCloudflared([string]$Exe) {
    $log = Join-Path $LogDir "cloudflared.log"
    if (Test-Path $log) { Remove-Item $log -Force }
    $proc = Start-Process -FilePath $Exe -ArgumentList "tunnel --no-autoupdate --url http://127.0.0.1:$Puerto" `
        -WindowStyle Hidden -PassThru -RedirectStandardError $log
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Milliseconds 700
        if ($proc.HasExited) { break }
        if (Test-Path $log) {
            $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" |
                Select-Object -First 1
            if ($m) { return @{ Proceso = $proc; Url = $m.Matches[0].Value } }
        }
    }
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
    Stop-ConError "cloudflared no entrego una URL publica (revisa tu conexion a internet). Detalle: $log"
}

$tunelInfo = $null
$app = $null
try {
    # ------------------------------------------------------------------ 1. comprobaciones
    Write-Paso "Comprobando requisitos"
    if (-not (Test-Path $Python)) {
        Stop-ConError "No existe .venv. Crealo con:  uv sync   (o python -m venv .venv y pip install -e .)"
    }
    if (-not (Test-Path ".env")) { Stop-ConError "Falta el archivo .env (copia .env.example y completalo)." }
    $null = docker info 2>&1
    if ($LASTEXITCODE -ne 0) { Stop-ConError "Docker no esta corriendo. Abre Docker Desktop y reintenta." }
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

    # Variables de otra sesion (p. ej. pruebas) tendrian prioridad sobre .env: se limpian.
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    # La URL real se define con el tunel; un valor valido temporal permite validar el resto.
    $env:WEBHOOK_BASE_URL = "https://validacion.local"
    & $Python -c "from app.core.config import get_settings; get_settings()" 2>&1 |
        Out-File (Join-Path $LogDir "config.log") -Encoding utf8
    if ($LASTEXITCODE -ne 0) {
        Get-Content (Join-Path $LogDir "config.log") | Select-Object -Last 15 | Write-Host
        Stop-ConError "La configuracion de .env no es valida (ver arriba)."
    }
    Write-Ok "Entorno virtual, .env y Docker OK"

    # ------------------------------------------------------------------ 2. base de datos
    Write-Paso "Levantando PostgreSQL"
    docker compose up -d db 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { Stop-ConError "No se pudo levantar el contenedor de la base de datos." }
    $dbId = (docker compose ps -q db).Trim()
    $estado = ""
    for ($i = 0; $i -lt 40; $i++) {
        $estado = (docker inspect -f "{{.State.Health.Status}}" $dbId).Trim()
        if ($estado -eq "healthy") { break }
        Start-Sleep -Seconds 1
    }
    if ($estado -ne "healthy") { Stop-ConError "PostgreSQL no quedo listo (estado: $estado)." }
    Write-Ok "PostgreSQL listo (puerto 5433)"

    # ------------------------------------------------------------------ 3. migraciones
    Write-Paso "Aplicando migraciones"
    & $Alembic upgrade head
    if ($LASTEXITCODE -ne 0) { Stop-ConError "Fallaron las migraciones." }
    Write-Ok "Base de datos al dia (las semillas se cargan solas al arrancar la app)"

    # ------------------------------------------------------------------ 4. puerto
    Write-Paso "Liberando el puerto $Puerto"
    $detenidos = Stop-UvicornDeEsteProyecto
    if ($detenidos -gt 0) {
        Write-Aviso "Se detuvieron $detenidos instancia(s) anteriores de este proyecto."
        Start-Sleep -Seconds 1
    }
    $ocupante = Get-ProcesoEnPuerto $Puerto | Select-Object -First 1
    if ($ocupante) {
        Stop-ConError ("El puerto $Puerto esta ocupado por otro programa (PID $($ocupante.ProcessId)): " +
            "$($ocupante.CommandLine)`n       Usa otro puerto:  .\iniciar.ps1 -Puerto 8020")
    }
    Write-Ok "Puerto $Puerto libre"

    # ------------------------------------------------------------------ 5. tunel
    Write-Paso "Abriendo tunel HTTPS"
    $ngrok = Find-Ejecutable "ngrok" @("C:\ngrok\ngrok.exe", "$env:LOCALAPPDATA\ngrok\ngrok.exe")
    $cloudflared = Find-Ejecutable "cloudflared" @("${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe",
        "$env:ProgramFiles\cloudflared\cloudflared.exe")
    if ($Tunel -eq "auto") { $Tunel = if ($ngrok) { "ngrok" } elseif ($cloudflared) { "cloudflared" } else { "" } }
    switch ($Tunel) {
        "ngrok" {
            if (-not $ngrok) { Stop-ConError "No se encontro ngrok." }
            $tunelInfo = Start-TunelNgrok $ngrok
        }
        "cloudflared" {
            if (-not $cloudflared) { Stop-ConError "No se encontro cloudflared." }
            $tunelInfo = Start-TunelCloudflared $cloudflared
        }
        default { Stop-ConError "Instala ngrok o cloudflared para exponer la app a Telegram." }
    }
    $env:WEBHOOK_BASE_URL = $tunelInfo.Url
    $env:AUTO_SET_WEBHOOK = "false"
    Write-Ok "$Tunel -> $($tunelInfo.Url)  (reenvia a 127.0.0.1:$Puerto)"

    # ------------------------------------------------------------------ 6. app + webhooks
    Write-Paso "Arrancando la aplicacion"
    $argsApp = @("app.main:app", "--host", "127.0.0.1", "--port", "$Puerto")
    if ($Recargar) { $argsApp += @("--reload", "--reload-dir", "app") }
    $app = Start-Process -FilePath $Uvicorn -ArgumentList $argsApp -NoNewWindow -PassThru

    $saludable = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 750
        if ($app.HasExited) { Stop-ConError "La aplicacion se cerro al arrancar (ver el log de arriba)." }
        try {
            $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Puerto/health" -TimeoutSec 2
            if ($h.status -eq "ok") { $saludable = $true; break }
        } catch { }
    }
    if (-not $saludable) { Stop-ConError "La aplicacion no respondio en /health." }

    # Comprobar que el tunel llega a ESTA app (y no a otro servidor)
    try {
        $remoto = Invoke-RestMethod -Uri "$($tunelInfo.Url)/health" -TimeoutSec 15 `
            -Headers @{ "ngrok-skip-browser-warning" = "1" }
        if ($remoto.status -ne "ok") { throw "respuesta inesperada" }
        Write-Ok "El tunel llega a la app"
    } catch {
        Write-Aviso "No se pudo comprobar /health a traves del tunel: $($_.Exception.Message)"
    }

    Write-Paso "Registrando los 3 webhooks en Telegram"
    $registro = (Get-Date).ToUniversalTime()
    $registroLog = Join-Path $LogDir "webhooks.log"
    $registrado = $false
    for ($intento = 1; $intento -le 4; $intento++) {
        & $Python -m app.bot.webhooks set *> $registroLog
        if ($LASTEXITCODE -eq 0) { $registrado = $true; break }
        $detalle = Get-Content $registroLog -Raw
        if ($detalle -match "Unauthorized|Not Found|401|404") {
            Stop-ConError "Telegram rechazo un token de bot. Revisa BOT_TOKEN_* en .env (detalle: $registroLog)."
        }
        if ($intento -lt 4) {
            Write-Aviso "Sin conexion con Telegram (intento $intento de 4). Reintentando en 5 s..."
            Start-Sleep -Seconds 5
        }
    }
    if (-not $registrado) {
        Stop-ConError ("No se pudo conectar con api.telegram.org tras 4 intentos. Revisa tu " +
            "conexion a internet (Wi-Fi, VPN, proxy o firewall) y vuelve a ejecutar .\iniciar.bat. " +
            "Detalle: $registroLog")
    }
    Start-Sleep -Seconds 3
    $info = @()
    try {
        $infoTexto = & $Python -m app.bot.webhooks info 2>$null | Out-String
        if ($LASTEXITCODE -eq 0) { $info = $infoTexto | ConvertFrom-Json }
    } catch { }
    if (-not $info) {
        Write-Aviso "Webhooks registrados, pero no se pudo consultar su estado (red). Se continua."
    }
    foreach ($w in $info) {
        # Telegram conserva el ultimo error aunque sea de antes; solo se muestran los nuevos.
        $errorTxt = ""
        if ($w.last_error_message -and $w.last_error_date -and
            ([DateTime]::Parse($w.last_error_date).ToUniversalTime() -ge $registro)) {
            $errorTxt = "  ERROR: $($w.last_error_message)"
        }
        $pendientes = if ($w.pending_update_count -gt 0) { "  ($($w.pending_update_count) mensaje(s) en cola)" } else { "" }
        Write-Ok ("{0,-9} {1}{2}{3}" -f $w.channel, $w.url, $pendientes, $errorTxt)
    }

    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host " Eje Turismo en marcha. Envia /start a los 3 bots." -ForegroundColor Green
    Write-Host " Local:  http://127.0.0.1:$Puerto/health" -ForegroundColor Green
    Write-Host " Tunel:  $($tunelInfo.Url)" -ForegroundColor Green
    Write-Host " Ctrl+C para detener todo." -ForegroundColor Green
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host ""

    Wait-Process -Id $app.Id
}
finally {
    Write-Host "`nDeteniendo..." -ForegroundColor Cyan
    if ($app -and -not $app.HasExited) {
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$($app.Id)" |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $app.Id -Force -ErrorAction SilentlyContinue
    }
    if ($tunelInfo -and -not $tunelInfo.Proceso.HasExited) {
        Stop-Process -Id $tunelInfo.Proceso.Id -Force -ErrorAction SilentlyContinue
    }
    foreach ($k in $EnvBackup.Keys) {
        if ($null -eq $EnvBackup[$k]) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }
        else { Set-Item "Env:$k" $EnvBackup[$k] }
    }
    Write-Host "Listo. La base de datos sigue encendida (docker compose stop db para apagarla)." -ForegroundColor Cyan
}
