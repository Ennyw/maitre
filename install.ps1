# Installs (or updates) Maitre on a Windows PC. Needs no git and no admin rights.
#   irm https://raw.githubusercontent.com/Ennyw/maitre/main/install.ps1 | iex
$ErrorActionPreference = "Stop"
# Install the latest published release, never the work in progress on the main branch.
# MAITRE_INSTALL_SOURCE (a folder or zip) overrides that; release CI uses it to test this script.
if ($env:MAITRE_INSTALL_SOURCE) {
  $zip = $env:MAITRE_INSTALL_SOURCE
} else {
  try {
    $tag = (Invoke-RestMethod "https://api.github.com/repos/Ennyw/maitre/releases/latest" -Headers @{ "User-Agent" = "maitre-installer" }).tag_name
  } catch { $tag = $null }
  if (-not $tag) { throw "Could not reach GitHub to find the latest Maitre release. Check your internet connection (a work proxy may block it) and try again." }
  $zip = "https://github.com/Ennyw/maitre/archive/refs/tags/$tag.zip"
}
$home_ = Join-Path $env:LOCALAPPDATA "Maitre"
$venv  = Join-Path $home_ "venv"
$exe   = Join-Path $venv "Scripts\maitre.exe"

function Find-Python {
  foreach ($c in @("py -3", "python")) {
    try {
      $parts = $c.Split(" ")
      $v = & $parts[0] @($parts | Select-Object -Skip 1) -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null
      if ($LASTEXITCODE -eq 0 -and [version]$v -ge [version]"3.10") { return $c }
    } catch {}
  }
  return $null
}

Write-Host "Setting up Maitre..." -ForegroundColor Cyan
$py = Find-Python
if (-not $py) {
  Write-Host "Python 3.10+ not found. Installing it (a few minutes)..."
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements | Out-Null
  $env:Path = [Environment]::GetEnvironmentVariable("Path","User") + ";" + [Environment]::GetEnvironmentVariable("Path","Machine")
  $py = Find-Python
  if (-not $py) { throw "Python install did not finish. Install Python 3.12 from python.org, then run this again." }
}

Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$venv*" } | Stop-Process -Force
New-Item -ItemType Directory -Force $home_ | Out-Null
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { $pp = $py.Split(" "); & $pp[0] @($pp | Select-Object -Skip 1) -m venv $venv }
& (Join-Path $venv "Scripts\python.exe") -m pip install -q --disable-pip-version-check --upgrade --force-reinstall $zip
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $exe)) {
  throw "Downloading Maitre's parts failed. If this is a work PC, a proxy may block Python downloads (pypi.org): ask IT, or try from another network."
}

# Desktop shortcut (opens the dashboard) and a Startup shortcut (keeps checking reviews after a reboot).
$sh = New-Object -ComObject WScript.Shell
$ico = Join-Path $home_ "maitre.ico"
Copy-Item (Join-Path $venv "Lib\site-packages\maitre\defaults\maitre.ico") $ico -Force
Set-Content -Path (Join-Path ([Environment]::GetFolderPath("Desktop")) "Maitre.url") -Value "[InternetShortcut]`r`nURL=http://127.0.0.1:8080`r`nIconFile=$ico`r`nIconIndex=0`r`n" -Encoding ASCII
$s = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Startup")) "Maitre.lnk"))
$s.TargetPath = Join-Path $venv "Scripts\pythonw.exe"
$s.Arguments = '-c "from maitre.server import run; run()"'
$s.WorkingDirectory = $home_; $s.IconLocation = $ico; $s.Save()

if ($env:MAITRE_INSTALL_NO_START) { Write-Host "Installed."; exit 0 }
Write-Host "Done. Opening Maitre. Maitre now starts by itself when you log in; the Maitre icon on the desktop opens it." -ForegroundColor Green
Write-Host "Maitre runs silently in the background (no window to close). Leave the PC on and logged in: it only checks reviews while it is running."
Start-Process (Join-Path $venv "Scripts\pythonw.exe") -ArgumentList '-c "from maitre.server import run; run()"' -WorkingDirectory $home_
Start-Sleep 3; Start-Process "http://127.0.0.1:8080"
