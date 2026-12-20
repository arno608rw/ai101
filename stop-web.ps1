$ErrorActionPreference = "SilentlyContinue"
$LabRoot = "C:\AI\LLM-Speed-Lab"

Write-Host "[stop-web] Stopping Web Playground (port 8090) ..."
Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^python' -and $_.CommandLine -match 'LLM-Speed-Lab\\web\\server\.py'
} | ForEach-Object {
    Write-Host "  Stopping PID $($_.ProcessId)"
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}

Write-Host "[stop-web] Stopping Basalt server (port 8080) ..."
& "$LabRoot\stop-server.ps1"
Write-Host "[stop-web] Done."
