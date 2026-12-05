# Installs (or updates) Maitre on a Windows PC. Needs no git and no admin rights.
#   irm https://raw.githubusercontent.com/Ennyw/maitre/main/install.ps1 | iex
$ErrorActionPreference = "Stop"
$zip  = "https://github.com/Ennyw/maitre/archive/refs/heads/main.zip"
$home_ = Join-Path $env:LOCALAPPDATA "Maitre"
$venv  = Join-Path $home_ "venv"
$exe   = Join-Path $venv "Scripts\maitre.exe"

function Find-Python {
  foreach ($c in @(@("py","-3"), @("python"))) {
    try {
      $v = & $c[0] $c[1..9] -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null
      if ($LASTEXITCODE -eq 0 -and [version]$v -ge [version]"3.10") { return ,$c }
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

New-Item -ItemType Directory -Force $home_ | Out-Null
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { & $py[0] $py[1..9] -m venv $venv }
& (Join-Path $venv "Scripts\python.exe") -m pip install -q --upgrade --force-reinstall $zip
if (-not (Test-Path $exe)) { throw "Install failed. Check your internet connection and try again." }

# Desktop shortcut (opens the dashboard) and a Startup shortcut (keeps checking reviews after a reboot).
$sh = New-Object -ComObject WScript.Shell
$d = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Maitre.lnk"))
$d.TargetPath = $exe; $d.WorkingDirectory = $home_; $d.Save()
$s = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Startup")) "Maitre.lnk"))
$s.TargetPath = "$env:ComSpec"
$s.Arguments = "/c set MAITRE_NO_BROWSER=1&& `"$exe`""
$s.WindowStyle = 7; $s.WorkingDirectory = $home_; $s.Save()

Write-Host "Done. Opening Maitre. Next time, use the Maitre icon on the desktop." -ForegroundColor Green
Write-Host "Keep that window open (or minimised): Maitre only checks reviews while it is running."
& $exe
