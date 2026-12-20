param(
    [int]$BasaltPort = 8080,
    [int]$WebPort = 8090,
    [int]$MaxContext = 32768,
    [string]$Vision = "dynamic"
)

$ErrorActionPreference = "Stop"
$LabRoot = "C:\AI\LLM-Speed-Lab"
$WebServer = Join-Path $LabRoot "web\server.py"
$LogDir = Join-Path $LabRoot "logs"
$WebLog = Join-Path $LogDir "web-server.log"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

# 1. Start (or restart with Vision enabled) Basalt winner if needed
$needBasaltStart = $true
$basaltListening = Get-NetTCPConnection -LocalPort $BasaltPort -State Listen -ErrorAction SilentlyContinue
if ($basaltListening) {
    try {
        $bh = Invoke-RestMethod -Uri "http://127.0.0.1:$BasaltPort/health" -TimeoutSec 2 -ErrorAction Stop
        if ($Vision -eq "off" -or $bh.images -eq $true) {
            $needBasaltStart = $false
            Write-Host "[start-web] Basalt already listening on port $BasaltPort (images=$($bh.images))"
        } else {
            Write-Host "[start-web] Basalt on port $BasaltPort has images=$($bh.images) -> restarting with Vision=$Vision ..."
        }
    } catch {
        Write-Host "[start-web] Basalt health failed -> restarting ..."
    }
}
if ($needBasaltStart) {
    Write-Host "[start-web] Starting Basalt winner on port $BasaltPort (Vision=$Vision) ..."
    powershell -NoProfile -ExecutionPolicy Bypass -File "$LabRoot\start-winner.ps1" -Port $BasaltPort -MaxContext $MaxContext -Vision $Vision
    if ($LASTEXITCODE -ne 0) {
        throw "Basalt failed to start (exit code $LASTEXITCODE)"
    }
}

# 2. Restart web server cleanly on port 8090
Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^python' -and $_.CommandLine -match 'LLM-Speed-Lab\\web\\server\.py'
} | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Milliseconds 300

$pyExe = (Get-Command python -ErrorAction Stop).Source
$cmd = "cmd.exe /c `"`"$pyExe`" `"$WebServer`" --host 0.0.0.0 --port $WebPort > `"$WebLog`" 2>&1`""
$si = New-CimInstance -ClassName Win32_ProcessStartup -Property @{ ShowWindow = [uint16]0 } -ClientOnly
$res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $cmd
    CurrentDirectory = $LabRoot
    ProcessStartupInformation = $si
}
if ($res.ReturnValue -ne 0) { throw "Win32_Process.Create failed: $($res.ReturnValue)" }

# 3. Wait for /api/health
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 300
    try {
        $h = Invoke-RestMethod -Uri "http://127.0.0.1:$WebPort/api/health" -TimeoutSec 2 -ErrorAction Stop
        Write-Host "[start-web] READY -> http://127.0.0.1:$WebPort (Basalt ok=$($h.ok), model=$($h.model_id), state=$($h.state))"
        exit 0
    } catch {}
}
Write-Host "[start-web] Timed out waiting for web server! Log tail:"
Get-Content $WebLog -Tail 20 -ErrorAction SilentlyContinue
exit 1
