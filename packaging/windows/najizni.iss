; Najizni setup for Windows (Inno Setup 6.5 or newer).
; Built by packaging/build.py, which passes:
;   /DAppVersion=0.7.0  /DSourceDir=...\dist\Najizni  /DOutputDir=...\dist
;   /DIconFile=...\najizni.ico  /DWithArabic=1 (when the compiler has Arabic.isl)
;
; Installs for the current user only (no administrator prompt), into
; %LOCALAPPDATA%\Programs\Najizni. The user's files (library, transcripts,
; downloaded Whisper models) live in %APPDATA%\Najizni and are kept on
; uninstall unless the user asks to delete them.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F1D2C55-6B0E-4C55-9A7E-2D9C1E5A7B31}
AppName=Najizni
AppVerName=Najizni {#AppVersion}
AppVersion={#AppVersion}
AppPublisher=Najizni
AppPublisherURL=https://github.com/MAHDI-ALGHAMDI/NAJZNY
AppSupportURL=https://github.com/MAHDI-ALGHAMDI/NAJZNY/issues
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\Najizni
DefaultGroupName=Najizni
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=Najizni-Setup-{#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\Najizni.exe
UninstallDisplayName=Najizni
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
#ifdef WithArabic
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
#endif

[CustomMessages]
english.DeleteData=Also delete your Najizni files?%n%nThis removes your library (recordings, transcripts, summaries, exams) and the downloaded Whisper models in:%n%1%n%nChoose No to keep them for a later install. Ollama and its models are a separate program and are not touched.
english.OpenNajizni=Open Najizni
#ifdef WithArabic
arabic.DeleteData=هل تريد حذف ملفات نجزني أيضًا؟%n%nسيحذف هذا مكتبتك (التسجيلات والنصوص والملخصات والاختبارات) ونماذج Whisper المنزّلة في:%n%1%n%nاختر «لا» للاحتفاظ بها لتثبيت لاحق. Ollama ونماذجه برنامج منفصل ولن يُمسّ.
arabic.OpenNajizni=افتح نجزني
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Najizni"; Filename: "{app}\Najizni.exe"
Name: "{autodesktop}\Najizni"; Filename: "{app}\Najizni.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Najizni.exe"; Description: "{cm:OpenNajizni}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Files the app writes next to itself (none today), and PyInstaller's caches.
Type: filesandordirs; Name: "{app}\_internal\__pycache__"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
  begin
    DataDir := ExpandConstant('{userappdata}\Najizni');
    if DirExists(DataDir) then
      if MsgBox(FmtMessage(CustomMessage('DeleteData'), [DataDir]),
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
