; AutoSub Learn - instalator Windows pentru Inno Setup 6.
; Ruleaza din radacina repository-ului: iscc installer\installer.iss
; Inputul PyInstaller: installer\dist\AutoSubLearn\
; Outputul: installer\output\AutoSub-Learn-Setup-0.1.0.exe

#define MyAppName "AutoSub Learn"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "M4tixPro"
#define MyAppURL "https://github.com/M4tixPro/AutoSub-Learn"
#define MyAppExeName "AutoSubLearn.exe"

#ifndef DistDir
  #define DistDir AddBackslash(SourcePath) + "dist\AutoSubLearn"
#endif

[Setup]
; Pastreaza acelasi AppId intre versiuni pentru upgrade/uninstall curat.
AppId={{7B2C6D54-9F3A-4C1E-8B7D-5A0E2C4F6D19}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultGroupName={#MyAppName}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
OutputDir=output
OutputBaseFilename=AutoSub-Learn-Setup-{#MyAppVersion}
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
; Desktop shortcut is enabled by default; users can uncheck it in Setup.
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Files]
; Include the executable and all PyInstaller one-folder runtime files.
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Documentation is optional; the setup still compiles if Core has not added it yet.
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "README.md"; DestDir: "{app}"; DestName: "INSTALLER-README.md"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "Local subtitle generator"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "Local subtitle generator"; Tasks: desktopicon
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent unchecked
