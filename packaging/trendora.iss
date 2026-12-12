; Inno Setup script — TRENDORA AI Windows installer.
; Build:  ISCC.exe packaging\trendora.iss   (requires Inno Setup 6)
; Input:  packaging\dist\TRENDORA-AI\*  (PyInstaller onedir output)
; Output: packaging\output\TRENDORA-AI-Setup.exe

#define MyAppName "TRENDORA AI"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Khemraj Bhattarai"
#define MyAppExeName "TRENDORA-AI.exe"

[Setup]
AppId={{8F3B2C4A-1D5E-4A6B-9C7D-2E8F0A1B3C4D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\TRENDORA AI
DefaultGroupName=TRENDORA AI
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=output
OutputBaseFilename=TRENDORA-AI-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a Desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "dist\TRENDORA-AI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\TRENDORA AI"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\TRENDORA AI"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch TRENDORA AI"; Flags: nowait postinstall skipifsilent
