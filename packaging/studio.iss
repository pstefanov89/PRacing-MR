; PRacing MR Studio installer (Inno Setup 6). Built by build_studio.ps1:
;   ISCC /DAppVersion=0.12.0 /DSourceDir=dist\PRacingStudio /DOutputDir=dist studio.iss
; 12.12: installs for all users in Program Files (admin; before it was per-user in %LOCALAPPDATA%\Programs).
; Studio only reads its own folder (the layer is copied from there to %LOCALAPPDATA%\PRacing-MR\PRacingXR), so a
; read-only Program Files is fine. The OpenXR layer is registered from Studio ("Inject"); uninstall unregisters it.
; Settings and the wheel model are in %LOCALAPPDATA%\PRacing-MR: install never touches them, uninstall asks.
; An older per-user install is removed on install (its uninstall entry, folder and shortcuts; the layer stays).
; Wizard pictures: packaging\wizard\*.bmp (make_wizard_images.py).
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppNumVersion
  #define AppNumVersion AppVersion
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
AppVerName=PRacing MR Studio {#AppVersion}
AppPublisher=PRacingLab
AppPublisherURL=https://www.pracinglab.com/
AppSupportURL=https://github.com/pstefanov89/PRacing-MR/issues
AppUpdatesURL=https://pracinglab.com/en/pracing-mr/
AppCopyright=GNU GPL v3
VersionInfoVersion={#AppNumVersion}
VersionInfoProductName=PRacing MR
; the same text as in the exe and the layer DLL (x.y.z.0): SignPath checks that they match
VersionInfoProductTextVersion={#AppNumVersion}.0
DefaultDirName={autopf}\PRacing MR Studio
DefaultGroupName=PRacing MR
DisableProgramGroupPage=yes
PrivilegesRequired=admin
; Studio holds this mutex (gui.APP_MUTEX): setup and uninstall ask to close it first
AppMutex=PRacingMRStudio
OutputDir={#OutputDir}
OutputBaseFilename=PRacingStudio-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=PRacing MR Studio
UninstallDisplayIcon={app}\PRacingStudio.exe
SetupIconFile=..\studio\pracing_mr\assets\pracing.ico
WizardStyle=modern
WizardImageFile=wizard\side_100.bmp,wizard\side_200.bmp
WizardSmallImageFile=wizard\small_100.bmp,wizard\small_200.bmp
LicenseFile=..\LICENSE
CloseApplications=yes
; 19.12: no language question; Windows display language picks it (Bulgarian -> bg, anything else -> en, the first)
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "bg"; MessagesFile: "compiler:Languages\Bulgarian.isl"

[CustomMessages]
en.KeepOrDelete=Also delete your PRacing MR settings and wheel model?%n%n%1%n%nChoose No to keep them for a later install (recommended if you will install again).
bg.KeepOrDelete=Да се изтрият ли и настройките на PRacing MR и моделът на волана?%n%n%1%n%nИзберете „Не“, за да останат за следваща инсталация (препоръчително, ако ще инсталирате пак).
en.LayerInUse=The PRacingXR layer could not be removed completely: a game may still be running with it. Close the game; the leftover files are in%n%1
bg.LayerInUse=Слоят PRacingXR не можа да се махне изцяло: може би игра още го ползва. Затворете играта; останалите файлове са в%n%1

; 20.12: the Privacy page (SignPath: the privacy policy is shown during setup, with options to turn sending off)
en.PrivacyCaption=Privacy
bg.PrivacyCaption=Поверителност
en.PrivacyDescription=What PRacing MR Studio sends over the internet, and what you allow.
bg.PrivacyDescription=Какво праща PRacing MR Studio по интернет и какво разрешавате.
en.PrivacyText=PRacing MR sends nothing about you unless you allow it or ask for it.%n%n- Anonymous usage data (only if you tick it below): once a day a random installation number, the Studio version, your PC (Windows, CPU, GPU, RAM, headset), your wheel base, the games the layer ran in, the video memory used (all programs, the game, PRacing MR) and the main settings. No name, no files, no contact; your IP address is not stored. If you leave it off, Studio asks once.%n- Report a problem sends a report only when you click Send.%n- Share my model sends your wheel model, photo and text only when you click Share; they become public, your e-mail (optional) does not.%n- Update check: at start Studio asks GitHub for the newest version number. Nothing about you is sent.%n%nYou can change both any time in Studio, About. Full privacy policy: github.com/pstefanov89/PRacing-MR#privacy
bg.PrivacyText=PRacing MR не праща нищо за вас, освен ако не го разрешите или поискате.%n%n- Анонимни данни (само ако отметнете по-долу): веднъж на ден случаен номер на инсталацията, версията на Studio, компютърът (Windows, процесор, видеокарта, RAM, очила), базата на волана, игрите, в които е работил слоят, ползваната видео памет (всички програми, играта, PRacing MR) и основните настройки. Без име, файлове и контакт; IP адресът не се пази. Ако не отметнете, Studio ще попита веднъж.%n- Report a problem праща доклад само когато натиснете Send.%n- Share my model праща модела на волана, снимката и текста само когато натиснете Share; те стават публични, имейлът (по желание) - не.%n- Проверка за обновления: при старт Studio пита GitHub за номера на най-новата версия. Нищо за вас не се праща.%n%nИ двете се сменят по всяко време в Studio, About. Пълната политика: github.com/pstefanov89/PRacing-MR#privacy
en.PrivacyTelemetry=Share anonymous usage data (helps make PRacing MR better)
bg.PrivacyTelemetry=Споделяй анонимни данни (помага PRacing MR да става по-добър)
en.PrivacyUpdates=Check for updates when Studio starts
bg.PrivacyUpdates=Проверявай за обновления при старт на Studio

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\PRacing MR Studio"; Filename: "{app}\PRacingStudio.exe"
Name: "{group}\{cm:UninstallProgram,PRacing MR Studio}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\PRacing MR Studio"; Filename: "{app}\PRacingStudio.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Run]
; as the user who started setup, not as admin: Studio writes the settings to that user's %LOCALAPPDATA%
Filename: "{app}\PRacingStudio.exe"; Description: "{cm:LaunchProgram,PRacing MR Studio}"; Flags: nowait postinstall skipifsilent runasoriginaluser
; 19.12: Studio updated itself (updates.run_installer: /SILENT /PRACINGRESTART=1): start it again when done
Filename: "{app}\PRacingStudio.exe"; Flags: nowait runasoriginaluser; Check: RestartAfterUpdate

[UninstallDelete]
; written by the Privacy page (WriteInstallChoices), not listed in [Files]
Type: files; Name: "{app}\install_choices.ini"

[UninstallRun]
; the uninstaller is already admin: no extra UAC prompt for the HKLM layer key
Filename: "{app}\PRacingStudio.exe"; Parameters: "--layer-install unregister"; Flags: waituntilterminated runhidden; RunOnceId: "UnregisterLayer"

[Code]
// 12.12: the per-user installer (before 0.12.2) registered in HKCU; this one is admin and registers in HKLM, so it
// would not see the old one. Its uninstaller is not run: it would unregister the layer (Studio re-registers it, but
// the game would lose it until then). Only the entry, the old folder (if not the same as the new one) and its
// shortcuts go.
const
  OldUninstKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{52A09D96-4E4D-4C7E-A5E6-14BA192340F8}_is1';

var
  DeleteUserData: Boolean;
  // 20.12: the Privacy page
  PrivacyPage: TWizardPage;
  TelemetryBox, UpdatesBox: TNewCheckBox;
  WasTelemetry, WasUpdatesOff: Boolean;

function RestartAfterUpdate(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:PRACINGRESTART|0}') = '1');
end;

function UserDataDir(): String;
begin
  Result := ExpandConstant('{localappdata}\PRacing-MR');
end;

// 20.12: the Privacy page (after the license). SignPath: the privacy policy is shown during setup, with options to
// turn the sending off. The boxes start as Studio has them now (studio.json, written by json.dumps(indent=2));
// anonymous data is never ticked in advance (consent). Studio applies the choice once (install_choices.py).
procedure CreatePrivacyPage();
var
  Json: AnsiString;
  Memo: TNewMemo;
  BoxH, Gap: Integer;
begin
  if LoadStringFromFile(UserDataDir() + '\studio.json', Json) then begin
    WasTelemetry := Pos('"telemetry": true', Json) > 0;
    WasUpdatesOff := Pos('"update_check": false', Json) > 0;
  end;
  PrivacyPage := CreateCustomPage(wpLicense, CustomMessage('PrivacyCaption'), CustomMessage('PrivacyDescription'));
  BoxH := ScaleY(20);
  Gap := ScaleY(8);

  UpdatesBox := TNewCheckBox.Create(PrivacyPage);
  UpdatesBox.Parent := PrivacyPage.Surface;
  UpdatesBox.Caption := CustomMessage('PrivacyUpdates');
  UpdatesBox.Width := PrivacyPage.SurfaceWidth;
  UpdatesBox.Height := BoxH;
  UpdatesBox.Top := PrivacyPage.SurfaceHeight - BoxH;
  UpdatesBox.Checked := not WasUpdatesOff;

  TelemetryBox := TNewCheckBox.Create(PrivacyPage);
  TelemetryBox.Parent := PrivacyPage.Surface;
  TelemetryBox.Caption := CustomMessage('PrivacyTelemetry');
  TelemetryBox.Width := PrivacyPage.SurfaceWidth;
  TelemetryBox.Height := BoxH;
  TelemetryBox.Top := UpdatesBox.Top - BoxH - ScaleY(4);
  TelemetryBox.Checked := WasTelemetry;

  Memo := TNewMemo.Create(PrivacyPage);
  Memo.Parent := PrivacyPage.Surface;
  Memo.Top := 0;
  Memo.Width := PrivacyPage.SurfaceWidth;
  Memo.Height := TelemetryBox.Top - Gap;
  Memo.ReadOnly := True;
  Memo.ScrollBars := ssVertical;
  Memo.Text := CustomMessage('PrivacyText');
end;

procedure InitializeWizard();
begin
  CreatePrivacyPage();
end;

// Only when the page was seen: the silent self-update keeps what Studio has.
procedure WriteInstallChoices();
var
  Tele, Upd: String;
begin
  if WizardSilent() then
    exit;
  if TelemetryBox.Checked then
    Tele := '1'
  else if WasTelemetry then
    Tele := '0'      // was on, now off
  else
    Tele := '';      // not decided: Studio asks once, as before
  if UpdatesBox.Checked then Upd := '1' else Upd := '0';
  SaveStringToFile(ExpandConstant('{app}\install_choices.ini'),
    '[privacy]' + #13#10 + 'id = ' + GetDateTimeString('yyyymmddhhnnss', #0, #0) + #13#10 +
    'telemetry = ' + Tele + #13#10 + 'update_check = ' + Upd + #13#10, False);
end;

procedure RemovePerUserInstall();
var
  OldDir, NewDir: String;
begin
  if not RegQueryStringValue(HKCU, OldUninstKey, 'InstallLocation', OldDir) then
    exit;
  OldDir := RemoveBackslash(OldDir);
  NewDir := RemoveBackslash(ExpandConstant('{app}'));
  Log('Per-user install found at ' + OldDir + ', removing it');
  RegDeleteKeyIncludingSubkeys(HKCU, OldUninstKey);
  // only our own folder, never something else the entry might point to
  if (CompareText(OldDir, NewDir) <> 0) and (CompareText(ExtractFileName(OldDir), 'PRacing MR Studio') = 0) and
     FileExists(OldDir + '\PRacingStudio.exe') then
    DelTree(OldDir, True, True, True);
  DeleteFile(ExpandConstant('{userprograms}\PRacing MR\PRacing MR Studio.lnk'));
  RemoveDir(ExpandConstant('{userprograms}\PRacing MR'));
  DeleteFile(ExpandConstant('{userdesktop}\PRacing MR Studio.lnk'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    RemovePerUserInstall();
  if CurStep = ssPostInstall then
    WriteInstallChoices();
end;

// Uninstall: settings and the wheel model are kept unless the user says otherwise (default No; silent = keep).
function InitializeUninstall(): Boolean;
begin
  Result := True;
  DeleteUserData := False;
  if DirExists(UserDataDir()) and not UninstallSilent() then
    DeleteUserData := MsgBox(FmtMessage(CustomMessage('KeepOrDelete'), [UserDataDir()]), mbConfirmation,
                             MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  LayerDir: String;
begin
  if CurUninstallStep <> usPostUninstall then
    exit;
  // the injected copy of the layer (already unregistered by [UninstallRun]); kept settings stay
  LayerDir := UserDataDir() + '\PRacingXR';
  if DirExists(LayerDir) then
    DelTree(LayerDir, True, True, True);
  if DeleteUserData then
    DelTree(UserDataDir(), True, True, True);
  if DirExists(LayerDir) and not UninstallSilent() then
    MsgBox(FmtMessage(CustomMessage('LayerInUse'), [LayerDir]), mbInformation, MB_OK);
end;
