param(
    [switch]$IncludeWsl
)

$ErrorActionPreference = "Continue"

# Stop ONLY processes belonging to C:\AI\LLM-Speed-Lab\engines (never touch memoryhub or unrelated tools).
$targets = Get-CimInstance Win32_Process | Where-Object {
    ($_.ExecutablePath -and $_.ExecutablePath -like "C:\AI\LLM-Speed-Lab\engines\*") -or
    ($_.CommandLine -and $_.CommandLine -like "*C:\AI\LLM-Speed-Lab\engines\*") -or
    ($_.Name -eq "python.exe" -and $_.CommandLine -match "basalt-v0\.10\.0-windows-x64.*serve\\server\.py")
}

if ($targets) {
    foreach ($t in $targets) {
        Write-Host "[stop-server] Stopping PID $($t.ProcessId) ($($t.Name))"
        Stop-Process -Id $t.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 2
} else {
    Write-Host "[stop-server] No Windows LLM-Speed-Lab server running."
}

if ($IncludeWsl) {
    & wsl -d Ubuntu-24.04 -- bash -lc "pkill -f 'llm-speed-lab/basalt' 2>/dev/null || true; pkill -f 'llm-speed-lab/polystrata' 2>/dev/null || true; pkill -f 'strata-poly' 2>/dev/null || true"
    Write-Host "[stop-server] Cleaned WSL2 LLM-Speed-Lab processes."
}

if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $gpu = nvidia-smi --query-gpu=memory.used,memory.free,memory.total --format=csv,noheader
    Write-Host "[stop-server] GPU: $gpu"
}
