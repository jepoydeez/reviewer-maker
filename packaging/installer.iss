; Makes ReviewerMakerSetup-x.y.z.exe:  ISCC /DVersion=2.0.0 packaging\installer.iss
; Installs for the current user only, so Windows doesn't ask for an administrator.
[Setup]
AppId={{6B0E0C5E-5B1B-4E0C-9D43-2B9C1C7D8A11}
AppName=Reviewer Maker
AppVersion={#Version}
AppVerName=Reviewer Maker {#Version}
AppPublisher=jepoydeez
AppPublisherURL=https://github.com/jepoydeez/reviewer-maker
DefaultDirName={localappdata}\Programs\Reviewer Maker
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=ReviewerMakerSetup-{#Version}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Reviewer Maker.exe
UninstallDisplayName=Reviewer Maker
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"

[InstallDelete]
; Files of the version before, so nothing old is left behind. Decks are in another folder and are never touched.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Reviewer Maker\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Reviewer Maker"; Filename: "{app}\Reviewer Maker.exe"
Name: "{autodesktop}\Reviewer Maker"; Filename: "{app}\Reviewer Maker.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Reviewer Maker.exe"; Description: "Open Reviewer Maker"; Flags: postinstall nowait skipifsilent
Filename: "{app}\Reviewer Maker.exe"; Flags: nowait; Check: Reopen

[Code]
function Reopen: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:REOPEN|0}') = '1');
end;

{ The app holds this mark while it is open. An update waits for it to close; a person is asked to close it. }
function StillOpen(Seconds: Integer): Boolean;
var i: Integer;
begin
  for i := 1 to Seconds * 4 do begin
    if not CheckForMutexes('ReviewerMakerIsOpen') then begin Result := False; exit; end;
    Sleep(250);
  end;
  Result := CheckForMutexes('ReviewerMakerIsOpen');
end;

function InitializeSetup: Boolean;
begin
  Result := True;
  if WizardSilent then begin
    Result := not StillOpen(60);
    exit;
  end;
  while Result and CheckForMutexes('ReviewerMakerIsOpen') do
    Result := MsgBox('Reviewer Maker is open. Close it, then press OK.', mbInformation, MB_OKCANCEL) = IDOK;
end;

function InitializeUninstall: Boolean;
begin
  Result := True;
  while Result and CheckForMutexes('ReviewerMakerIsOpen') do
    Result := MsgBox('Reviewer Maker is open. Close it, then press OK.', mbInformation, MB_OKCANCEL) = IDOK;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and not UninstallSilent then
    MsgBox('Reviewer Maker was removed. Your decks are still in ' + ExpandConstant('{localappdata}\ReviewerMaker') + '. Delete that folder too if you do not need them.', mbInformation, MB_OK);
end;
