<#

NOTES:
  - This script focuses on Open()/Close() cycles to exercise pooling.
  - Pooling is per-connection-string. Change ANYTHING in the connection string => new pool.
#>

# -----------------------------
# CONFIG (edit these as needed)
# -----------------------------

# Use ONE of these connection strings.

# (A) Windows Authentication (recommended if possible):
$ConnectionString = "Server=YOURSERVER\;Database=YOURDB;Trusted_Connection=True;Encrypt=True;TrustServerCertificate=True;Application Name=PoolStressTest;Pooling=True;Min Pool Size=0;Max Pool Size=200;Connect Timeout=5;"

# (B) SQL Authentication (if you must):
#$ConnectionString = "Server=YOURSERVER\;Database=YOURDB;User ID=User;Password=Password;Encrypt=True;TrustServerCertificate=True;Application Name=ConnectionPoolTest;Pooling=True;Min Pool Size=0;Max Pool Size=200;Connect Timeout=5;"

# How many concurrent workers (simulated clients) to run
[int]$Workers = 250

# Duration of the test
[int]$DurationSeconds = 1800

# How long each worker holds an open connection before closing (ms).
# 0 = open/close as fast as possible (very pool-stressful)
[int]$HoldOpenMs = 1

# Run a tiny query each time to include some server work
[bool]$RunQueryEachCycle = $true
$TestQuery = "SELECT 1;"

# To FILL the pool and hold it, set this > 0.
# This will open N connections and keep them open for the whole test, reducing pool availability.
[int]$PinnedConnections = 100

# Logging
#$ShowProgressEverySeconds = 5

# -----------------------------
# Implementation
# -----------------------------
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Data

function New-SqlConnection([string]$cs) {
    # Uses System.Data.SqlClient which is available on Windows PowerShell and most PS installs.
    return New-Object System.Data.SqlClient.SqlConnection($cs)
}

# Thread-safe counters
$opens        = 0L
$successOps   = 0L
$failOps      = 0L
$queryOps     = 0L
$script:TotalOps   = 0L
$script:TotalFail  = 0L
$failBag      = [System.Collections.Concurrent.ConcurrentBag[string]]::new()

$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
$endAt = [DateTime]::UtcNow.AddSeconds($DurationSeconds)

Write-Host "=== Connection Pool Stress Test ==="
Write-Host "Workers           : $Workers"
Write-Host "Duration (sec)     : $DurationSeconds"
Write-Host "HoldOpenMs         : $HoldOpenMs"
Write-Host "RunQueryEachCycle  : $RunQueryEachCycle"
Write-Host "PinnedConnections  : $PinnedConnections"
Write-Host "Max Pool Size (cs) : (see ConnectionString)"
Write-Host "----------------------------------"
Write-Host "Starting at        : $([DateTime]::Now)"
Write-Host ""

# Optionally pin some connections open for the whole run
$pinned = @()
if ($PinnedConnections -gt 0) {
    Write-Host "Pinning $PinnedConnections connections open..."
    for ($i=1; $i -le $PinnedConnections; $i++) {
        try {
            $c = New-SqlConnection $ConnectionString
            $c.Open()
            [System.Threading.Interlocked]::Increment([ref]$opens) | Out-Null
            $pinned += $c
        } catch {
            $failBag.Add("PIN ${i}: $($_.Exception.Message)")
            [System.Threading.Interlocked]::Increment([ref]$failOps) | Out-Null
        }
    }
    Write-Host "Pinned opened: $($pinned.Count)"
    Write-Host ""
}

# Runspaces for true concurrency
$iss  = [System.Management.Automation.Runspaces.InitialSessionState]::CreateDefault()
$pool = [System.Management.Automation.Runspaces.RunspaceFactory]::CreateRunspacePool(1, $Workers, $iss, $Host)
$pool.Open()

$jobs = New-Object System.Collections.Generic.List[object]

$scriptBlock = {
    param(
        [string]$CS,
        [int]$HoldMs,
        [bool]$DoQuery,
        [string]$Qry,
        [DateTime]$StopAtUtc
    )

    Add-Type -AssemblyName System.Data

    $localOps  = 0L
    $localFail = 0L

    while ([DateTime]::UtcNow -lt $StopAtUtc) {
        $conn = $null
        try {
            $conn = New-Object System.Data.SqlClient.SqlConnection($CS)
            $conn.Open()
            $localOps++

            if ($DoQuery) {
                $cmd = $conn.CreateCommand()
                $cmd.CommandText = $Qry
                $null = $cmd.ExecuteScalar()
            }

            if ($HoldMs -gt 0) {
                Start-Sleep -Milliseconds $HoldMs
            }
        }
        catch {
            $localFail++
        }
        finally {
            if ($conn) {
                try { $conn.Close() } catch {}
                $conn.Dispose()
            }
        }
    }

    return [pscustomobject]@{
        Ops  = $localOps
        Fail = $localFail
    }
}


# Start workers
for ($w=1; $w -le $Workers; $w++) {
    $ps = [PowerShell]::Create()
    $ps.RunspacePool = $pool

    $ps.AddScript($scriptBlock).AddArgument($ConnectionString).AddArgument($HoldOpenMs).AddArgument($RunQueryEachCycle).AddArgument($TestQuery).AddArgument($endAt) | Out-Null
    $handle = $ps.BeginInvoke()

    $jobs.Add([pscustomobject]@{
        PS = $ps
        Handle = $handle
    }) | Out-Null
}

# Progress loop
Write-Host ""
Write-Host "Running stress test..."
Write-Host ""

$lastPrint = [DateTime]::UtcNow

while ([DateTime]::UtcNow -lt $endAt) {
    Start-Sleep -Milliseconds 250

    if (([DateTime]::UtcNow - $lastPrint).TotalSeconds -ge 1) {
        $elapsed = $stopwatch.Elapsed.TotalSeconds
        if ($elapsed -lt 0.1) { $elapsed = 0.1 }

        # Aggregate completed runspaces so far
        $ops  = $script:TotalOps
        $fail = $script:TotalFail

        $rate = [math]::Round(($ops / $elapsed), 2)

        Write-Host ("[{0:N1}s] Ops: {1:N0} | Fail: {2:N0} | Ops/sec: {3}" `
            -f $elapsed, $ops, $fail, $rate)

        $lastPrint = [DateTime]::UtcNow
    }
}

# Collect results
foreach ($j in $jobs) {
    try {
        $result = $j.PS.EndInvoke($j.Handle)

        foreach ($r in $result) {
            [System.Threading.Interlocked]::Add([ref]$successOps, $r.Ops) | Out-Null
            [System.Threading.Interlocked]::Add([ref]$failOps, $r.Fail) | Out-Null

            if ($r.DidQuery) {
                [System.Threading.Interlocked]::Add([ref]$queryOps, $r.Ops) | Out-Null
            }

            foreach ($m in $r.Msgs) { $failBag.Add($m) }
        }
    } catch {
        $failBag.Add("Worker EndInvoke error: $($_.Exception.Message)")
        [System.Threading.Interlocked]::Increment([ref]$failOps) | Out-Null
    }
    finally {
        $j.PS.Dispose()
    }
}

# Close pinned
foreach ($c in $pinned) {
    try { $c.Close() } catch {}
    $c.Dispose()
}

$pool.Close()
$pool.Dispose()

$stopwatch.Stop()

# Summary
$elapsedTotal = [Math]::Max(0.001, $stopwatch.Elapsed.TotalSeconds)
$opsPerSec = $successOps / $elapsedTotal

Write-Host ""
Write-Host "=========== RESULTS ==========="
Write-Host ("Elapsed seconds   : {0:N2}" -f $elapsedTotal)
Write-Host ("Total operations  : {0:N0}" -f $successOps)
Write-Host ("Ops/sec           : {0:N2}" -f $opsPerSec)
Write-Host ("Failures          : {0:N0}" -f $failOps)
Write-Host ("Query cycles      : {0:N0}" -f $queryOps)

if ($failBag.Count -gt 0) {
    Write-Host ""
    Write-Host "Top failure messages (up to 10):"
    $failBag.ToArray() | Group-Object | Sort-Object Count -Descending | Select-Object -First 10 |
        ForEach-Object { Write-Host ("  ({0}) {1}" -f $_.Count, $_.Name) }
}

Write-Host "==============================="
Write-Host ""
Write-Host "Done. Press any key to close..."
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
