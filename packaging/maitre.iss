; Inno Setup recipe: builds Maitre-Setup.exe from the PyInstaller output in ..\dist\Maitre.
; Per-user install (no admin rights). Build:  iscc /DAppVersion=0.1.0 packaging\maitre.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F1B7C2E-3D4A-4E5B-9A10-5C2D8E7F4A31}
AppName=Maitre
AppVersion={#AppVersion}
AppPublisher=Maitre
DefaultDirName={localappdata}\Programs\Maitre
DefaultGroupName=Maitre
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Maitre-Setup
SetupIconFile=..\maitre\defaults\maitre.ico
UninstallDisplayIcon={app}\Maitre.exe
Compression=lzma2
SolidCompression=yes
CloseApplications=force
WizardStyle=modern
DisableProgramGroupPage=yes

[Files]
Source: "..\dist\Maitre\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autodesktop}\Maitre"; Filename: "{app}\Maitre.exe"
Name: "{autoprograms}\Maitre"; Filename: "{app}\Maitre.exe"

[Registry]
; start in the tray at login
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Maitre"; ValueData: """{app}\Maitre.exe"" --hidden"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Maitre.exe"; Description: "Open Maitre"; Flags: nowait postinstall skipifsilent
; an automatic update runs silently: start the tray app again, hidden
Filename: "{app}\Maitre.exe"; Parameters: "--hidden"; Flags: nowait; Check: WizardSilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM Maitre.exe"; Flags: runhidden; RunOnceId: "StopMaitre"
