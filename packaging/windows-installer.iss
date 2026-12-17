; Inno Setup script — the Windows installer, made from the SAME folder the zip is made from (dist\pxrd-review).
;
;   set PXRD_VERSION=0.22.1 & iscc packaging\windows-installer.iss      -> dist\out\pxrd-review-<version>-windows-x64-setup.exe
;
; Per-user, no administrator rights: it installs under %LOCALAPPDATA%\Programs\pxrd-review, adds a Start-menu entry
; (and a desktop shortcut when asked) and registers an uninstaller. It writes nothing outside that folder, changes no
; PATH and no file association. The tool's own state (%USERPROFILE%\.pxrd_review) is neither created nor removed here.

#define AppVersion GetEnv("PXRD_VERSION")
#if AppVersion == ""
  #error PXRD_VERSION is not set
#endif

[Setup]
AppId={{FFB1BAE6-2872-4719-A8AB-12FE52E8B996}
AppName=pxrd-review
AppVersion={#AppVersion}
AppVerName=pxrd-review {#AppVersion}
AppPublisherURL=https://github.com/toldxls/xl-eyes
AppSupportURL=https://github.com/toldxls/xl-eyes/issues
AppUpdatesURL=https://github.com/toldxls/xl-eyes/releases/latest
VersionInfoVersion={#AppVersion}
PrivilegesRequired=lowest
DefaultDirName={autopf}\pxrd-review
DisableProgramGroupPage=yes
DisableDirPage=auto
UninstallDisplayName=pxrd-review {#AppVersion}
UninstallDisplayIcon={app}\pxrd.exe
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\out
OutputBaseFilename=pxrd-review-{#AppVersion}-windows-x64-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; a running copy holds pxrd.exe open: the installer asks to close it instead of failing half-way
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; an upgrade replaces the bundle whole: a library file the new version no longer ships must not linger beside it
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\pxrd-review\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\pxrd-review"; Filename: "{app}\pxrd.exe"; WorkingDir: "{app}"; Comment: "PXRD mineral-review tool"
Name: "{autodesktop}\pxrd-review"; Filename: "{app}\pxrd.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\pxrd.exe"; Description: "Open pxrd-review now"; Flags: nowait postinstall skipifsilent
