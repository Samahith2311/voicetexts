; Inno Setup recipe for the installer. installer/build.py runs it.
#define Version "1.0.0"
#ifndef AppFolder
  #define AppFolder "..\dist\voicetexts"
#endif
#ifndef DataFolder
  #define DataFolder "{localappdata}\voicetexts"
#endif

[Setup]
AppId={{6C0E8A52-3B0B-4C39-9B57-0D7F2B6B1C11}
AppName=voicetexts
AppVersion={#Version}
AppPublisher=Samahith A
; For the current user only, so that no administrator is needed.
PrivilegesRequired=lowest
DefaultDirName={autopf}\voicetexts
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Setup and Uninstall ask to quit the app while it runs. See runtime.INSTANCE_NAME.
AppMutex=Local\voicetexts-dictation
; For the CUDA library, a zip file.
ArchiveExtraction=full
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\build\voicetexts\voicetexts.ico
UninstallDisplayIcon={app}\voicetexts.exe
OutputDir=..\dist
OutputBaseFilename=voicetexts-setup-{#Version}

[Tasks]
Name: "cuda"; Description: "Use the NVIDIA GPU (downloads 553 MB from pypi.org, needs 1.4 GB of free space). Without it, speech recognition is slower and less accurate."; GroupDescription: "Speed:"; Check: NeedsCuda
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked
Name: "startup"; Description: "Start voicetexts with Windows"; GroupDescription: "Shortcuts:"; Flags: unchecked

[InstallDelete]
; Libraries of an older version.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#AppFolder}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion
; NVIDIA's own package, the same one that requirements.txt installs.
Source: "https://files.pythonhosted.org/packages/20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl"; DestName: "nvidia_cublas_cu12.zip"; DestDir: "{app}\cuda"; Hash: "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661"; ExternalSize: 772_135_342; Tasks: cuda; Flags: external download extractarchive ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\voicetexts"; Filename: "{app}\voicetexts.exe"
Name: "{autodesktop}\voicetexts"; Filename: "{app}\voicetexts.exe"; Tasks: desktopicon
Name: "{autostartup}\voicetexts"; Filename: "{app}\voicetexts.exe"; Tasks: startup

[Run]
Filename: "{app}\voicetexts.exe"; Description: "Start voicetexts"; Flags: nowait postinstall skipifsilent

[Code]
function NeedsCuda: Boolean;
begin
  Result := FileExists(ExpandConstant('{sys}\nvcuda.dll')) and
    not FileExists(ExpandConstant('{autopf}\voicetexts\cuda\nvidia\cublas\bin\cublasLt64_12.dll'));
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Folder: String;
begin
  Folder := ExpandConstant('{#DataFolder}');
  if (Step = usPostUninstall) and DirExists(Folder) then
    if SuppressibleMsgBox('Do you also want to delete your settings, dictionary, snippets, ' +
      'tones and log?' + #13#10#13#10 + Folder + #13#10#13#10 +
      'Choose No to keep them.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(Folder, True, True, True);
end;
