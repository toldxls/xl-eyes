; Inno Setup script — the Windows installer, made from the SAME folder the zip is made from (dist\xl-eyes).
;
;   set PXRD_VERSION=0.22.1 & iscc packaging\windows-installer.iss      -> dist\out\xl-eyes-<version>-windows-x64-setup.exe
;
; Per-user, no administrator rights: it installs under %LOCALAPPDATA%\Programs\xl-eyes, adds a Start-menu entry
; (and a desktop shortcut when asked) and registers an uninstaller. It writes nothing outside that folder, changes no
; PATH and no file association. The tool's own state (%USERPROFILE%\.pxrd_review) is neither created nor removed here.

#define AppVersion GetEnv("PXRD_VERSION")
#if AppVersion == ""
  #error PXRD_VERSION is not set
#endif
; Windows' own version field takes four numbers only: a release candidate (0.23.0rc1) is no such thing
#define AppVersionNumeric GetEnv("PXRD_VERSION_NUMERIC")
#if AppVersionNumeric == ""
  #define AppVersionNumeric AppVersion
#endif

[Setup]
AppId={{FFB1BAE6-2872-4719-A8AB-12FE52E8B996}
AppName=xl-eyes
AppVersion={#AppVersion}
AppVerName=xl-eyes {#AppVersion}
AppPublisherURL=https://github.com/toldxls/xl-eyes
AppSupportURL=https://github.com/toldxls/xl-eyes/issues
AppUpdatesURL=https://github.com/toldxls/xl-eyes/releases/latest
VersionInfoVersion={#AppVersionNumeric}
PrivilegesRequired=lowest
DefaultDirName={autopf}\xl-eyes
DisableProgramGroupPage=yes
DisableDirPage=auto
UninstallDisplayName=xl-eyes {#AppVersion}
UninstallDisplayIcon={app}\xl-eyes.exe
SetupIconFile=icons\xl-eyes.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\out
OutputBaseFilename=xl-eyes-{#AppVersion}-windows-x64-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; a running copy holds xl-eyes.exe open: the installer asks to close it instead of failing half-way
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; an upgrade replaces the bundle whole: a library file the new version no longer ships must not linger beside it.
; ONLY where an earlier xl-eyes is: a folder picked by hand may hold another program's _internal.
Type: filesandordirs; Name: "{app}\_internal"; Check: EarlierCopyHere

[UninstallDelete]
; the tool updates itself in place (pxrd_review/selfupdate.py): the files of a LATER version are not in this
; installer's own list, so the bundle folder is removed whole — and what an update may have left beside it.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\.xl-eyes-update"
Type: filesandordirs; Name: "{app}\.xl-eyes-old"
Type: filesandordirs; Name: "{app}\.xl-eyes-new"

[Files]
Source: "..\dist\xl-eyes\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\dist\installer\READ ME.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\xl-eyes"; Filename: "{app}\xl-eyes.exe"; WorkingDir: "{app}"; Comment: "PXRD mineral-review tool"
Name: "{autodesktop}\xl-eyes"; Filename: "{app}\xl-eyes.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\xl-eyes.exe"; Description: "Open xl-eyes now"; Flags: nowait postinstall skipifsilent

[Code]
function EarlierCopyHere(): Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\xl-eyes.exe'));
end;

{ A folder picked by hand that already holds something else — another program's _internal, say — is not installed
  into: the files would be merged into it, and the uninstaller removes _internal whole. An earlier xl-eyes there is
  an upgrade; an empty or missing folder is a fresh install; anything else is refused, before a file is written
  (this is asked in a silent install too). }
function FolderHoldsSomethingElse(Dir: String): Boolean;
var
  Rec: TFindRec;
begin
  Result := False;
  if FileExists(AddBackslash(Dir) + 'xl-eyes.exe') then
    exit;
  if FindFirst(AddBackslash(Dir) + '*', Rec) then
  begin
    try
      repeat
        if (Rec.Name <> '.') and (Rec.Name <> '..') then
        begin
          Result := True;
          break;
        end;
      until not FindNext(Rec);
    finally
      FindClose(Rec);
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if FolderHoldsSomethingElse(ExpandConstant('{app}')) then
    Result := 'This folder is not empty and holds no earlier xl-eyes:' + #13#10 + ExpandConstant('{app}') + #13#10 + #13#10 +
              'xl-eyes is installed into a folder of its own. Choose an empty folder, or the folder of an earlier xl-eyes.';
end;
