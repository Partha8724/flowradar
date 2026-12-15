<#
  FlowRadar - automatic installer for Windows (PowerShell)

  One command (paste into PowerShell):
    irm https://raw.githubusercontent.com/Partha8724/flowradar/main/install-windows.ps1 | iex

  What it does:
    1. Installs Git, Python 3.12, Node.js LTS and cloudflared with winget (skips what you already have)
    2. Downloads FlowRadar to  %USERPROFILE%\flowradar  (or updates it if it is already there)
    3. Creates the settings files (.env) with a random MT5 bridge password
    4. Builds the web app and installs the Python packages (server + MT5 bridge)
    5. Puts "FlowRadar" and "FlowRadar MT5 Bridge" shortcuts on your Desktop
    6. Starts FlowRadar and opens http://localhost:8080

  Run it again any time to update to the newest version.
#>

$ErrorActionPreference = "Continue"  # native tools print to stderr; we check exit codes instead
$ProgressPreference = "SilentlyContinue"
$RepoUrl = "https://github.com/Partha8724/flowradar.git"
$Dir = Join-Path $env:USERPROFILE "flowradar"

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Ok($msg) { Write-Host "    $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "    $msg" -ForegroundColor Yellow }

function Refresh-Path {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

function Have($cmd) { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }

# Write text files without the UTF-8 BOM that Windows PowerShell 5 adds
function Write-Text($path, $lines) {
    $enc = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($path, (($lines -join "`r`n") + "`r`n"), $enc)
}

function Install-WithWinget($id, $name) {
    Write-Host "    Installing $name ..."
    winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements --scope user 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        # some packages don't support per-user installs - try machine scope
        winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements 2>&1 | Out-Null
    }
    Refresh-Path
}

function Get-Python {
    # Prefer the py launcher (avoids the Microsoft Store "python" stub)
    if (Have "py") {
        try {
            $exe = (& py -3 -c "import sys; print(sys.executable)" 2>$null)
            if ($exe -and (Test-Path $exe)) { return $exe.Trim() }
        } catch {}
    }
    foreach ($c in @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:ProgramFiles\Python312\python.exe"
    )) { if (Test-Path $c) { return $c } }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { return $cmd.Source }
    return $null
}

Write-Host "FlowRadar installer" -ForegroundColor White

# ---------------------------------------------------------------- 1. tools
Step "Checking tools (Git, Python, Node.js, cloudflared)"
if (-not (Have "winget")) {
    Write-Host "    winget is missing. Install 'App Installer' from the Microsoft Store, then run this again." -ForegroundColor Red
    Write-Host "    https://apps.microsoft.com/detail/9NBLGGH4NNS1"
    return
}
if (-not (Have "git")) { Install-WithWinget "Git.Git" "Git" } else { Ok "Git found" }
$Py = Get-Python
if (-not $Py) { Install-WithWinget "Python.Python.3.12" "Python 3.12"; $Py = Get-Python } else { Ok "Python found: $Py" }
if (-not (Have "npm.cmd")) { Install-WithWinget "OpenJS.NodeJS.LTS" "Node.js LTS" } else { Ok "Node.js found" }
if (-not (Have "cloudflared")) { Install-WithWinget "Cloudflare.cloudflared" "cloudflared (for phone access)" } else { Ok "cloudflared found" }
Refresh-Path

if (-not (Have "git")) { Write-Host "    Git did not install. Close PowerShell, open it again and re-run." -ForegroundColor Red; return }
if (-not $Py) { Write-Host "    Python did not install. Close PowerShell, open it again and re-run." -ForegroundColor Red; return }
if (-not (Have "npm.cmd")) { Write-Host "    Node.js did not install. Close PowerShell, open it again and re-run." -ForegroundColor Red; return }

# ---------------------------------------------------------------- 2. code
Step "Stopping a running FlowRadar (so every file can be updated)"
$stopped = 0
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.ProcessId -ne $PID -and $_.CommandLine -and ($_.Name -match '^(python|pythonw|py|cmd|cloudflared)(\.exe)?$') -and
    ($_.CommandLine -match 'flowradar' -or $_.CommandLine -match 'phone_link' -or $_.CommandLine -match 'trycloudflare|localhost:8080')
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $stopped++ }
try {
    Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction Stop | ForEach-Object {
        $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
        if ($p -and $p.Name -match 'python') { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue; $stopped++ }
    }
} catch {}
if ($stopped) { Ok "Stopped the old FlowRadar ($stopped windows/processes)"; Start-Sleep -Seconds 2 } else { Ok "Nothing was running" }

Step "Getting FlowRadar"
if (Test-Path (Join-Path $Dir ".git")) {
    # Force the newest version. Your .env, PASSWORD.txt, data\ (bot learning, keys) and mt5_bridge\.env are not part of
    # the code, so they are kept. Any code file you edited by hand is saved with "git stash" first.
    git -C $Dir stash push -q -m "flowradar-update-$(Get-Date -Format yyyyMMdd-HHmmss)" 2>$null | Out-Null
    git -C $Dir fetch --depth 1 origin main
    if ($LASTEXITCODE -ne 0) { Write-Host "    Could not download the update - check your internet connection." -ForegroundColor Red; return }
    git -C $Dir reset --hard origin/main
    if ($LASTEXITCODE -ne 0) { Write-Host "    Could not apply the update (a file may be open in another program). Close it and run this again." -ForegroundColor Red; return }
    $ver = (git -C $Dir log -1 --format="%h  %cd  %s" --date=format:"%Y-%m-%d %H:%M") 2>$null
    Ok "Updated to the newest version: $ver"
} else {
    if (Test-Path $Dir) {
        # an old unzipped copy without git - keep it, but move it out of the way
        $old = "$Dir-old-" + (Get-Date -Format "yyyyMMdd-HHmmss")
        Rename-Item -Path $Dir -NewName (Split-Path $old -Leaf)
        Warn "Moved your old copy to $old"
    }
    git clone --depth 1 $RepoUrl $Dir
    if ($LASTEXITCODE -ne 0) { Write-Host "    Download failed - check your internet connection." -ForegroundColor Red; return }
    Ok "Downloaded to $Dir"
}

# ---------------------------------------------------------------- 3. settings
Step "Settings"
$envFile = Join-Path $Dir ".env"
$bridgeEnv = Join-Path $Dir "mt5_bridge\.env"
if (-not (Test-Path $envFile)) {
    $token = -join ((48..57) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ })
    Write-Text $envFile ((Get-Content (Join-Path $Dir ".env.example")) -replace "^MT5_BRIDGE_TOKEN=.*", "MT5_BRIDGE_TOKEN=$token")
    Ok "Created .env"
} else {
    Ok ".env already exists (kept your settings)"
}
$token = ((Get-Content $envFile | Where-Object { $_ -match "^MT5_BRIDGE_TOKEN=" }) -replace "^MT5_BRIDGE_TOKEN=", "").Trim()

# Login password: needed so the phone link isn't open to everyone (and required for trading)
$pwLine = Get-Content $envFile | Where-Object { $_ -match "^APP_PASSWORD=" } | Select-Object -First 1
$appPw = if ($pwLine) { ($pwLine -replace "^APP_PASSWORD=", "").Trim() } else { "" }
if (-not $appPw) {
    $appPw = -join ((50..57) + (97..107) + (109..110) + (112..122) | Get-Random -Count 10 | ForEach-Object { [char]$_ })
    $lines = @(Get-Content $envFile | Where-Object { $_ -notmatch "^APP_PASSWORD=" }) + "APP_PASSWORD=$appPw"
    Write-Text $envFile $lines
    Ok "Created a login password"
}
Write-Text (Join-Path $Dir "PASSWORD.txt") @("FlowRadar login password: $appPw", "(change it with APP_PASSWORD= in $envFile)")

# Public mode: anyone with the link can view; trading always needs the password
$pubLine = Get-Content $envFile | Where-Object { $_ -match "^PUBLIC_VIEW=" } | Select-Object -First 1
$isPublic = $pubLine -match "^PUBLIC_VIEW=1"
$ans2 = Read-Host "    Let ANYONE with your link view FlowRadar without a password? Trading stays password-protected. (y/N)"
if ($ans2 -match "^[yY]") { $isPublic = $true } elseif ($ans2 -match "^[nN]") { $isPublic = $false }
$lines = @(Get-Content $envFile | Where-Object { $_ -notmatch "^PUBLIC_VIEW=" }) + ("PUBLIC_VIEW=" + ($(if ($isPublic) { "1" } else { "0" })))
Write-Text $envFile $lines
if ($isPublic) { Ok "Public mode ON: anyone with the link can view; only you can trade" } else { Ok "Private mode: the password is needed to view" }
if (-not (Test-Path $bridgeEnv)) {
    Write-Text $bridgeEnv ((Get-Content (Join-Path $Dir "mt5_bridge\.env.example")) `
        -replace "^SERVER_URL=.*", "SERVER_URL=ws://127.0.0.1:8080/ingest/mt5" `
        -replace "^BRIDGE_TOKEN=.*", "BRIDGE_TOKEN=$token")
    Ok "Created mt5_bridge\.env (same password as the server)"
}

# ---------------------------------------------------------------- 4. build
Step "Building the web app (takes 1-3 minutes the first time)"
Push-Location (Join-Path $Dir "web")
npm.cmd ci --no-audit --no-fund --loglevel=error
if ($LASTEXITCODE -ne 0) { Pop-Location; Write-Host "    npm install failed" -ForegroundColor Red; return }
if (Test-Path "dist") { Remove-Item -Recurse -Force "dist" -ErrorAction SilentlyContinue }  # never serve an old build
npm.cmd run build --silent
if ($LASTEXITCODE -ne 0 -or -not (Test-Path "dist\index.html")) { Pop-Location; Write-Host "    web build failed" -ForegroundColor Red; return }
Pop-Location
Ok "Web app built"

Step "Installing Python packages"
& $Py -m pip install --upgrade pip -q 2>$null | Out-Null
& $Py -m pip install -q -r (Join-Path $Dir "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "    pip install failed (server)" -ForegroundColor Red; return }
& $Py -m pip install -q -r (Join-Path $Dir "mt5_bridge\requirements.txt")
if ($LASTEXITCODE -ne 0) { Warn "MT5 bridge packages failed to install - forex/gold from MT5 won't work, crypto still will." }
Ok "Packages installed"

# ---------------------------------------------------------------- 5. launchers + shortcuts
Step "Creating start files and Desktop shortcuts"
$runServer = Join-Path $Dir "run-server.cmd"
$runBridge = Join-Path $Dir "run-mt5-bridge.cmd"
$runPhone = Join-Path $Dir "run-phone-link.cmd"
@"
@echo off
title FlowRadar server (close this window to stop)
cd /d "$Dir\backend"
start "" http://localhost:8080
"$Py" -m flowradar
pause
"@ | Set-Content $runServer -Encoding ASCII
@"
@echo off
title FlowRadar MT5 bridge (MetaTrader 5 must be open and logged in)
cd /d "$Dir\mt5_bridge"
"$Py" bridge.py
pause
"@ | Set-Content $runBridge -Encoding ASCII
@"
@echo off
title FlowRadar phone link - open the https://...trycloudflare.com address on your phone
cd /d "$Dir"
"$Py" tools\phone_link.py
pause
"@ | Set-Content $runPhone -Encoding ASCII

$runAll = Join-Path $Dir "start-everything.cmd"
@"
@echo off
title FlowRadar - starting everything
cd /d "$Dir"
echo Starting FlowRadar server...
start "FlowRadar server" "$runServer"
timeout /t 10 /nobreak >nul
tasklist /FI "IMAGENAME eq terminal64.exe" 2>nul | find /I "terminal64.exe" >nul
if not errorlevel 1 (
  echo MetaTrader 5 is open - starting the MT5 bridge...
  start "FlowRadar MT5 bridge" "$runBridge"
) else (
  echo MetaTrader 5 is not open - forex/gold from MT5 skipped.
)
echo Starting the phone link...
start "FlowRadar phone link" "$runPhone"
echo.
echo All started. You can close this small window.
timeout /t 8 >nul
"@ | Set-Content $runAll -Encoding ASCII

$desktop = [Environment]::GetFolderPath("Desktop")
$shell = New-Object -ComObject WScript.Shell
foreach ($s in @(
    @{ Name = "FlowRadar START ALL"; Target = $runAll },
    @{ Name = "FlowRadar"; Target = $runServer },
    @{ Name = "FlowRadar MT5 Bridge"; Target = $runBridge },
    @{ Name = "FlowRadar Phone Link"; Target = $runPhone }
)) {
    $lnk = $shell.CreateShortcut((Join-Path $desktop "$($s.Name).lnk"))
    $lnk.TargetPath = $s.Target
    $lnk.WorkingDirectory = $Dir
    $lnk.Save()
}
# one-click updater
$upd = $shell.CreateShortcut((Join-Path $desktop "FlowRadar UPDATE.lnk"))
$upd.TargetPath = "powershell.exe"
$upd.Arguments = '-NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/Partha8724/flowradar/main/install-windows.ps1 | iex"'
$upd.WorkingDirectory = $env:USERPROFILE
$upd.Save()
Ok "Desktop shortcuts: FlowRadar START ALL, FlowRadar UPDATE, FlowRadar, FlowRadar MT5 Bridge, FlowRadar Phone Link"

# Optional: start everything automatically when Windows starts
$startup = [Environment]::GetFolderPath("Startup")
$autoLnk = Join-Path $startup "FlowRadar START ALL.lnk"
$ans = Read-Host "    Start FlowRadar automatically when Windows starts? (y/N)"
if ($ans -match "^[yY]") {
    $lnk = $shell.CreateShortcut($autoLnk)
    $lnk.TargetPath = $runAll
    $lnk.WorkingDirectory = $Dir
    $lnk.WindowStyle = 7
    $lnk.Save()
    Ok "Auto-start ON (remove it any time by deleting 'FlowRadar START ALL' from shell:startup)"
} elseif (Test-Path $autoLnk) {
    Ok "Auto-start stays ON (already set up earlier)"
}

# ---------------------------------------------------------------- 6. start
Step "Starting FlowRadar (server + phone link + MT5 bridge if MetaTrader is open)"
Start-Process -FilePath $runAll

Write-Host "`nDone! FlowRadar is opening at http://localhost:8080" -ForegroundColor Green
Write-Host "Your login password: $appPw   (also saved in $Dir\PASSWORD.txt)" -ForegroundColor Yellow
Write-Host "Next time just double-click 'FlowRadar START ALL' on your Desktop."
Write-Host "Phone: open the https://....trycloudflare.com address shown in the 'phone link' window (it changes on every start)."
Write-Host "Tip: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to $envFile and the phone link is sent to your Telegram automatically."
