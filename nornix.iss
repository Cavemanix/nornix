; Inno Setup-skript för Nornix – skapar ett vanligt installationsprogram (Nornix-Setup.exe)
#define AppName "Nornix"
#ifndef AppVersion
  #define AppVersion "1.5.1"
#endif
#define Publisher "Cavemanix"

[Setup]
AppId={{6F1E2A4C-8B3D-4C59-9A7E-2D5B1C0F7A31}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#Publisher}
AppPublisherURL=https://github.com/Cavemanix/nornix
AppCopyright=Skapad av Cavemanix
CloseApplications=yes
RestartApplications=yes
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=installer
OutputBaseFilename=Nornix-Setup
SetupIconFile=nornix.ico
UninstallDisplayIcon={app}\Nornix.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Installeras för den egna användaren – kräver inga administratörsrättigheter
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\Nornix\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\Nornix.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Nornix.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Nornix.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
