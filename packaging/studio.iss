; PRacing MR Studio installer (Inno Setup 6). Built by build_studio.ps1:
;   ISCC /DAppVersion=0.12.0 /DSourceDir=dist\PRacingStudio /DOutputDir=dist studio.iss
; Per-user install (no admin). The OpenXR layer is registered from Studio ("Inject", asks for admin once);
; uninstall unregisters it (admin prompt). Settings stay in %LOCALAPPDATA%\PRacing-MR.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\PRacingStudio"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

[Setup]
AppId={{52A09D96-4E4D-4C7E-A5E6-14BA192340F8}
AppName=PRacing MR Studio
AppVersion={#AppVersion}
AppPublisher=PRacingLab
AppPublisherURL=https://github.com/pstefanov89/PRacing-MR
DefaultDirName={localappdata}\Programs\PRacing MR Studio
DefaultGroupName=PRacing MR
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=PRacingStudio-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\PRacingStudio.exe
SetupIconFile=..\studio\pracing_mr\assets\pracing.ico
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "bg"; MessagesFile: "compiler:Languages\Bulgarian.isl"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\PRacing MR Studio"; Filename: "{app}\PRacingStudio.exe"
Name: "{userdesktop}\PRacing MR Studio"; Filename: "{app}\PRacingStudio.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Run]
Filename: "{app}\PRacingStudio.exe"; Description: "{cm:LaunchProgram,PRacing MR Studio}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\PRacingStudio.exe"; Parameters: "--layer-install unregister"; Flags: shellexec waituntilterminated runhidden; Verb: "runas"; RunOnceId: "UnregisterLayer"
