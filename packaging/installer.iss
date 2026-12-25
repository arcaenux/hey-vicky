; The recipe for Inno Setup: it turns the folder dist\HeyVicky into one installer.
; Run with:  iscc /DVersion=0.2.0 packaging\installer.iss

#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6C0F1B0E-5B0B-4C39-9B7B-0B9B4C7E2D51}
AppName=Hey Vicky
AppVersion={#Version}
AppPublisher=arcaenux
AppPublisherURL=https://github.com/arcaenux/hey-vicky
AppSupportURL=https://github.com/arcaenux/hey-vicky/issues
; Only for the user who installs it, so no administrator is needed.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Hey Vicky
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=vicky.ico
UninstallDisplayIcon={app}\HeyVicky.exe
OutputDir=..\dist
OutputBaseFilename=HeyVicky-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"
Name: startup; Description: "Start Vicky together with Windows"; Flags: unchecked

[InstallDelete]
; An update must not leave old parts behind. Your own data is in another folder.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\HeyVicky\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Hey Vicky"; Filename: "{app}\HeyVicky.exe"
Name: "{autodesktop}\Hey Vicky"; Filename: "{app}\HeyVicky.exe"; Tasks: desktopicon
Name: "{userstartup}\Hey Vicky"; Filename: "{app}\HeyVicky.exe"; Tasks: startup

[Run]
Filename: "{app}\HeyVicky.exe"; Description: "Start Vicky now"; Flags: nowait postinstall skipifsilent

[Code]
{ Uninstalling keeps your memories, unless you say that they can go. }
procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Folder: String;
begin
  Folder := ExpandConstant('{localappdata}\HeyVicky');
  if (Step = usPostUninstall) and DirExists(Folder) and not UninstallSilent then
    if MsgBox('Also delete her memories, your settings and your key? This cannot be undone.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(Folder, True, True, True);
end;
