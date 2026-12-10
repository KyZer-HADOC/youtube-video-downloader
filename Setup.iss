; KyZer YouBe per-user installer
#define MyAppName "KyZer YouBe"
#define MyAppVersion "2.0.10"
#define MyAppPublisher "KyZer_HADOC"
#define MyAppExeName "KyZer YouBe.exe"

[Setup]
AppId={{C1A6E9AA-BB0F-4D2B-95A5-78E442F065A3}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\KyZer YouBe
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer
OutputBaseFilename=KyZer-YouBe-Setup
SetupIconFile=KyZer YouBe.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/normal
SolidCompression=no
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
CloseApplications=yes
RestartApplications=no
Uninstallable=yes
VersionInfoVersion=2.0.10.0
VersionInfoProductName=KyZer YouBe
VersionInfoCompany=KyZer_HADOC
VersionInfoDescription=KyZer YouBe Windows Installer

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "dist\KyZer YouBe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\KyZer YouBe"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\KyZer YouBe"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch KyZer YouBe"; Flags: nowait postinstall skipifsilent

[Code]
var
  IsUpdate: Boolean;

function InitializeSetup(): Boolean;
var
  UninstallKey: string;
begin
  UninstallKey := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{C1A6E9AA-BB0F-4D2B-95A5-78E442F065A3}_is1';
  IsUpdate := RegKeyExists(HKCU, UninstallKey) or RegKeyExists(HKLM, UninstallKey);
  Result := True;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := IsUpdate and (PageID = wpSelectDir);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if not IsUpdate then
    Exit;

  WizardForm.Caption := 'Update KyZer YouBe';

  if CurPageID = wpWelcome then
  begin
    WizardForm.WelcomeLabel1.Caption := 'Welcome to the KyZer YouBe Update Wizard';
    WizardForm.WelcomeLabel2.Caption :=
      'This will update KyZer YouBe on your computer.' + #13#10 + #13#10 +
      'Your settings, download history, logs, downloaded files, and other existing files will be kept.';
  end
  else if CurPageID = wpReady then
  begin
    WizardForm.ReadyLabel.Caption := 'Ready to update KyZer YouBe';
    WizardForm.NextButton.Caption := 'Update';
    WizardForm.ReadyMemo.Lines.Text :=
      'KyZer YouBe will be updated in:' + #13#10 +
      ExpandConstant('{app}') + #13#10 + #13#10 +
      'Existing user data and other files will be kept.';
  end
  else if CurPageID = wpInstalling then
  begin
    WizardForm.PageNameLabel.Caption := 'Updating KyZer YouBe';
    WizardForm.PageDescriptionLabel.Caption := 'Please wait while KyZer YouBe is updated.';
  end
  else if CurPageID = wpFinished then
  begin
    WizardForm.FinishedHeadingLabel.Caption := 'KyZer YouBe updated successfully!';
    WizardForm.FinishedLabel.Caption := 'KyZer YouBe has been updated on your computer.';
  end;
end;
