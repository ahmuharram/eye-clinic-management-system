; Inno Setup script: makes EyeClinic-Setup-<version>.exe
; Build with installer\build_installer.bat (after PyInstaller).

#define AppName "EyeClinic"
#define AppVersion "1.0.0"
#define AppPublisher "Demo Eye Clinic"

[Setup]
AppId={{A8F172B3-1875-4ECE-BA96-B39E011F628A}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\EyeClinic
DefaultGroupName=EyeClinic
DisableProgramGroupPage=yes
OutputDir=..\dist_installer
OutputBaseFilename=EyeClinic-Setup-{#AppVersion}
SetupIconFile=..\frontend\resources\app.ico
UninstallDisplayIcon={app}\EyeClinic.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
; installing a new version over the old one just replaces the program
CloseApplications=yes

[Files]
Source: "..\dist\EyeClinic\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\EyeClinic"; Filename: "{app}\EyeClinic.exe"
Name: "{group}\EyeClinic - Connection Settings"; Filename: "{app}\EyeClinic.exe"; Parameters: "--connection-settings"
Name: "{autodesktop}\EyeClinic"; Filename: "{app}\EyeClinic.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: checkedonce

[Run]
Filename: "{app}\EyeClinic.exe"; Description: "Start EyeClinic"; Flags: nowait postinstall skipifsilent

; The connection settings and logs live in %APPDATA%\EyeClinic and are
; NOT removed by the uninstaller or replaced by an update.
