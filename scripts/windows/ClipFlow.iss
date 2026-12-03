#define Root "..\.."

[Setup]
AppId=ClipFlow.Windows
AppName=ClipFlow
AppVersion={#GetEnv("CLIPFLOW_VERSION")}
AppPublisher=ClipFlow
DefaultDirName={localappdata}\ClipFlow\Program
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
OutputDir={#Root}\build\windows
OutputBaseFilename=ClipFlow-Windows-x64-Setup
UninstallDisplayIcon={app}\ClipFlow.exe
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Files]
Source: "{#Root}\build\windows\app\ClipFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Root}\outputs\ClipFlow Chrome\*"; DestDir: "{app}\Chrome"; Excludes: "LISEZ-MOI.txt"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "fr.tubesave.chrome.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Root}\build\windows\Deno-LICENSE.txt"; DestDir: "{app}\Notices"; Flags: ignoreversion
Source: "{#Root}\LICENSE"; DestDir: "{app}\Notices"; Flags: ignoreversion
Source: "{#Root}\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\Notices"; Flags: ignoreversion
Source: "{#Root}\LICENSES\*"; DestDir: "{app}\Notices"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\fr.tubesave.chrome"; ValueType: string; ValueData: "{app}\fr.tubesave.chrome.json"; Flags: uninsdeletevalue uninsdeletekeyifempty
