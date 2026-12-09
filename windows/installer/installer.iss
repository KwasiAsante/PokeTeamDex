#define MyAppName      "PokeTeamDex"
#define MyAppPublisher "Asante"
#define MyAppExeName   "poke_team_dex.exe"
#define MyAppURL       "https://github.com/KwasiAsante/poke_team_dex"
#define MyAppRegKey    "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\" + \
                       "{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}_is1"

[Setup]
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName={#MyAppName}
AppVersion={#AppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues

; Re-use the previous install location if one exists, otherwise default
; to Program Files. The [Code] section overrides this at runtime.
DefaultDirName={autopf}\{#MyAppName}
UsePreviousAppDir=yes

DefaultGroupName={#MyAppName}
AllowNoIcons=yes

OutputDir={#OutputDir}
OutputBaseFilename={#OutputFilename}

Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=admin

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
; Both shortcuts are ticked by default; users can untick before installing.
Name: "startmenu"; Description: "Create a &Start Menu shortcut";  GroupDescription: "Shortcuts:"; Flags: checkedonce
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: checkedonce

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}";                            Filename: "{app}\{#MyAppExeName}"; Tasks: startmenu
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}";      Filename: "{uninstallexe}";        Tasks: startmenu
Name: "{autodesktop}\{#MyAppName}";                      Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; \
  Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; \
  Flags: nowait postinstall skipifsilent

; ── Pascal script ─────────────────────────────────────────────────────────

[Code]

{ ── Version helpers ─────────────────────────────────────────────────── }

{ Read a string value from this installer's uninstall registry key.
  HKLM is the registry view of the current install mode (64-bit view in
  64-bit mode, 32-bit view otherwise); HKCU covers per-user installs. }
function ReadUninstallValue(const Name: String): String;
begin
  Result := '';
  if not RegQueryStringValue(HKLM, '{#MyAppRegKey}', Name, Result) then
    RegQueryStringValue(HKCU, '{#MyAppRegKey}', Name, Result);
end;

{ Architecture of this install mode, as shown in messages. }
function OwnArchLabel: String;
begin
  if Is64BitInstallMode then Result := '64-bit' else Result := '32-bit';
end;

{ Version of an install of the OTHER architecture (#551): our uninstall key
  in the other registry view. Inno Setup keeps 64-bit and 32-bit installs in
  separate views, so a key there means the other architecture. '' if none. }
function GetOtherArchVersion(var ArchLabel: String): String;
begin
  Result := '';
  ArchLabel := '';
  if not IsWin64 then Exit; { 32-bit Windows has only one view }
  if Is64BitInstallMode then
  begin
    if RegQueryStringValue(HKLM32, '{#MyAppRegKey}', 'DisplayVersion', Result) then
      ArchLabel := '32-bit';
  end
  else
  begin
    if RegQueryStringValue(HKLM64, '{#MyAppRegKey}', 'DisplayVersion', Result) then
      ArchLabel := '64-bit';
  end;
end;

function GetInstalledVersion: String;
begin
  Result := ReadUninstallValue('DisplayVersion');
end;

function GetInstalledLocation: String;
begin
  Result := ReadUninstallValue('InstallLocation');
end;

function GetUninstallString: String;
begin
  Result := ReadUninstallValue('UninstallString');
end;

{ Compare two dotted-version strings (e.g. "1.2.3").
  Returns:  1  if A > B
            0  if A = B
           -1  if A < B }
function CompareVersion(const A, B: String): Integer;
var
  PA, PB, NA, NB: Integer;
  SA, SB: String;
begin
  SA := A; SB := B;
  Result := 0;
  repeat
    PA := Pos('.', SA); PB := Pos('.', SB);

    if PA > 0 then begin NA := StrToIntDef(Copy(SA,1,PA-1),0); SA := Copy(SA,PA+1,MaxInt); end
    else            begin NA := StrToIntDef(SA,0);               SA := ''; end;

    if PB > 0 then begin NB := StrToIntDef(Copy(SB,1,PB-1),0); SB := Copy(SB,PB+1,MaxInt); end
    else            begin NB := StrToIntDef(SB,0);               SB := ''; end;

    if NA > NB then begin Result :=  1; Exit; end;
    if NA < NB then begin Result := -1; Exit; end;
  until (SA = '') and (SB = '');
end;

{ ── Setup initialisation ─────────────────────────────────────────────── }

{ Called before the wizard is shown.
  Handles all version-comparison scenarios and may abort setup (#551):
    other architecture installed → block
    same version installed       → block
    newer version installed      → block
    older version installed      → confirm, then upgrade in its folder }
function InitializeSetup: Boolean;
var
  Installed, NewVer, OtherVer, OtherArch: String;
  Cmp: Integer;
begin
  Result    := True;
  NewVer    := '{#AppVersion}';

  { ── Other architecture (checked first) ─────────────────────────── }
  OtherVer := GetOtherArchVersion(OtherArch);
  if OtherVer <> '' then
  begin
    SuppressibleMsgBox(
      '{#MyAppName} ' + OtherVer + ' (' + OtherArch + ') is installed on this computer.' + #13#10 +
      'This installer is {#MyAppName} ' + NewVer + ' (' + OwnArchLabel + ').' + #13#10#13#10 +
      'Download a ' + OtherArch + ' installer newer than ' + OtherVer + ', or uninstall ' +
      '{#MyAppName} ' + OtherVer + ' first and make sure the version you want to install ' +
      'is compatible with your system.',
      mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;

  Installed := GetInstalledVersion;

  if Installed = '' then
    Exit; { Fresh install — proceed normally }

  Cmp := CompareVersion(NewVer, Installed);

  if Cmp = 0 then
  begin
    { ── Same version ───────────────────────────────────────────────── }
    SuppressibleMsgBox(
      '{#MyAppName} ' + Installed + ' is already installed on this computer.' + #13#10 +
      'To reinstall, please uninstall the current version first.',
      mbInformation, MB_OK, IDOK);
    Result := False;
  end
  else if Cmp > 0 then
  begin
    { ── Upgrading to a newer version ─────────────────────────────── }
    Result := MsgBox(
      '{#MyAppName} ' + Installed + ' is currently installed.' + #13#10 +
      'This will update it to version ' + NewVer + '.' + #13#10#13#10 +
      'Your settings and data will be preserved.' + #13#10#13#10 +
      'Continue with the update?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON1) = IDYES;
  end
  else
  begin
    { ── Newer version installed: no downgrades ───────────────────── }
    SuppressibleMsgBox(
      '{#MyAppName} ' + Installed + ' is already installed on this computer, which is ' +
      'newer than this installer ({#MyAppName} ' + NewVer + ').' + #13#10#13#10 +
      'To install ' + NewVer + ', please uninstall the existing version first.',
      mbInformation, MB_OK, IDOK);
    Result := False;
  end;
end;

{ Override the default install directory with the previous install location. }
function GetPreviousInstallDir(Default: String): String;
var
  Loc: String;
begin
  Loc := GetInstalledLocation;
  if (Loc <> '') and DirExists(Loc) then
    Result := Loc
  else
    Result := Default;
end;

{ ── Install step ─────────────────────────────────────────────────────── }

procedure SilentUninstall;
var
  UninstStr: String;
  P, Code:   Integer;
begin
  UninstStr := GetUninstallString;
  if UninstStr = '' then Exit;

  { Strip surrounding quotes, then isolate the exe path from any extra args }
  UninstStr := RemoveQuotes(Trim(UninstStr));
  P := Pos(' /', UninstStr);
  if P > 0 then UninstStr := TrimRight(Copy(UninstStr, 1, P - 1));

  if FileExists(UninstStr) then
    Exec(UninstStr, '/SILENT /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep <> ssInstall then Exit;

  { Only an upgrade gets this far with something installed (InitializeSetup
    blocks the rest): silently remove the old installation so the new one
    has a clean slate to write into. }
  if GetInstalledVersion <> '' then
    SilentUninstall;
end;

{ ── Directory initialisation ─────────────────────────────────────────── }

procedure InitializeWizard;
begin
  { Point the install-dir page at the existing location if one is found }
  WizardForm.DirEdit.Text := GetPreviousInstallDir(ExpandConstant('{autopf}\{#MyAppName}'));
end;
