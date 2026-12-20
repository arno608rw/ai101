param(
    [string]$Model = "D:\AI-Models\LLM-Speed-Lab\qwen4-th-nvfp4\Qwen4-35B-A3B-TH-NVFP4.basalt",
    [int]$Port = 8080,
    [int]$MaxContext = 16384,
    [string]$Kv = "nvfp4",
    [string]$PleIo = "ram",
    [string]$Drafter = "dflash2",
    [int]$Spec = -1,
    [int]$MaxRunning = 1,
    [bool]$FitMaxTokens = $false,
    [string]$PoolAffinity = "",
    [int]$PoolWorkers = 0,
    [int]$KvResident = 0,
    [int]$AdaptEvery = -1,
    [int]$AdaptSwaps = -1,
    [int]$ResidentBudgetGib = 0,
    [int]$VramReserveMib = 0,
    [string]$Vision = "dynamic",
    [string]$LogPath = "C:\AI\LLM-Speed-Lab\logs\basalt-server.log",
    [string]$ConfigPath = "C:\AI\LLM-Speed-Lab\logs\basalt-config.json"
)

$ErrorActionPreference = "Stop"
$LabRoot = "C:\AI\LLM-Speed-Lab"
$BasaltExe = "C:\AI\LLM-Speed-Lab\engines\basalt\basalt-v0.10.0-windows-x64\bin\basalt.exe"

powershell -NoProfile -ExecutionPolicy Bypass -File "$LabRoot\stop-server.ps1" | Out-Null

$engineCfg = [ordered]@{
    "max-context" = $MaxContext
    "kv"          = $Kv
    "ple-io"      = $PleIo
}
if ($Drafter -and $Drafter -ne "default") { $engineCfg["drafter"] = $Drafter }
if ($Spec -ge 0) { $engineCfg["spec"] = $Spec }
if ($PoolAffinity) { $engineCfg["pool-affinity"] = $PoolAffinity }
if ($PoolWorkers -gt 0) { $engineCfg["pool-workers"] = $PoolWorkers }
if ($KvResident -gt 0) { $engineCfg["kv-resident"] = $KvResident }
if ($AdaptEvery -ge 0) { $engineCfg["adapt-every"] = $AdaptEvery }
if ($AdaptSwaps -ge 0) { $engineCfg["adapt-swaps"] = $AdaptSwaps }
if ($ResidentBudgetGib -gt 0) { $engineCfg["resident-budget-gib"] = $ResidentBudgetGib }
if ($VramReserveMib -gt 0) { $engineCfg["vram-reserve-mib"] = $VramReserveMib }
if ($Vision -and $Vision -ne "off") { $engineCfg["vision"] = $Vision }
if ($MaxRunning -gt 1) { $engineCfg["max-running"] = $MaxRunning }
if ($FitMaxTokens) { $engineCfg["fit-max-tokens"] = $true }

$serverCfg = [ordered]@{
    "host" = "127.0.0.1"
    "port" = $Port
}

$cfgObj = [ordered]@{
    "server" = $serverCfg
    "engine" = $engineCfg
    "models" = @([ordered]@{ "model" = $Model })
}

$json = $cfgObj | ConvertTo-Json -Depth 6
[System.IO.File]::WriteAllText($ConfigPath, $json, (New-Object System.Text.UTF8Encoding($false)))
Remove-Item $LogPath -Force -ErrorAction SilentlyContinue

# Validate config first
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$chkOut = & $BasaltExe config check $ConfigPath 2>&1
$chkCode = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($chkCode -ne 0) {
    Write-Host "[start-basalt] Config check FAILED:"
    $chkOut | ForEach-Object { Write-Host $_ }
    exit 78
}

$cmd = "cmd.exe /c `"`"$BasaltExe`" serve --config `"$ConfigPath`" > `"$LogPath`" 2>&1`""
$startup = New-CimInstance -ClassName Win32_ProcessStartup -Property @{ ShowWindow = [uint16]0 } -ClientOnly
$res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $cmd
    CurrentDirectory = $LabRoot
    ProcessStartupInformation = $startup
}
if ($res.ReturnValue -ne 0) { throw "Win32_Process.Create failed: $($res.ReturnValue)" }

Write-Host "[start-basalt] Launched PID $($res.ProcessId) -> waiting for http://127.0.0.1:$Port/health ..."
for ($i = 0; $i -lt 360; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2 -ErrorAction Stop
        if ($h) {
            $m = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/metrics" -TimeoutSec 2 -ErrorAction Stop
            $st = if ($m.models -and $m.models.Count -gt 0) { $m.models[0].status.value } else { "" }
            if ($st -eq "loaded" -or ($m.live -and $m.live.state -in @("idle","ready"))) {
                Write-Host "[start-basalt] READY after $([math]::Round($i*0.5,1))s (model=$($m.models[0].id), state=$st)"
                exit 0
            }
            if ($st -eq "error" -or (Test-Path $LogPath) -and (Select-String -Path $LogPath -Pattern "did not load:" -Quiet)) {
                Write-Host "[start-basalt] Model failed to load! Log tail:"
                Get-Content $LogPath -Tail 30 -ErrorAction SilentlyContinue
                exit 1
            }
        }
    } catch {}
    if (-not (Get-Process -Id $res.ProcessId -ErrorAction SilentlyContinue)) {
        Write-Host "[start-basalt] Exited early! Log tail:"
        Get-Content $LogPath -Tail 35 -ErrorAction SilentlyContinue
        exit 1
    }
}
Write-Host "[start-basalt] Timed out! Log tail:"
Get-Content $LogPath -Tail 35 -ErrorAction SilentlyContinue
exit 1
