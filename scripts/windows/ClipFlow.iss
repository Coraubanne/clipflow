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
Source: "{#Root}\build\windows\Chrome\*"; DestDir: "{app}\Chrome"; Excludes: "LISEZ-MOI.txt"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "fr.tubesave.chrome.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Root}\build\windows\Deno-LICENSE.txt"; DestDir: "{app}\Notices"; Flags: ignoreversion
Source: "{#Root}\LICENSE"; DestDir: "{app}\Notices"; Flags: ignoreversion
Source: "{#Root}\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\Notices"; Flags: ignoreversion
Source: "{#Root}\LICENSES\*"; DestDir: "{app}\Notices"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Root}\build\windows\installed-version.txt"; DestDir: "{app}"; Flags: ignoreversion

[Registry]
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\fr.tubesave.chrome"; ValueType: string; ValueData: "{app}\fr.tubesave.chrome.json"; Flags: uninsdeletevalue uninsdeletekeyifempty

[Code]
function OpenProcess(Access: Cardinal; Inherit: Boolean; ProcessId: Cardinal): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: Cardinal): Cardinal;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function ClipFlowParent: Integer;
begin
  Result := StrToIntDef(ExpandConstant('{param:CLIPFLOWPARENT|0}'), 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ParentHandle: THandle;
begin
  Result := '';
  if ClipFlowParent <= 0 then
    Exit;
  ParentHandle := OpenProcess($00100000, False, ClipFlowParent);
  if ParentHandle = 0 then
    Exit;
  try
    if WaitForSingleObject(ParentHandle, 15000) <> 0 then
      Result := 'ClipFlow is still running. Please retry the update.';
  finally
    CloseHandle(ParentHandle);
  end;
end;

procedure DeinitializeSetup;
begin
  if ClipFlowParent > 0 then
    DeleteFile(ExpandConstant('{localappdata}\ClipFlow\Data\Updates\installing'));
end;
