; Tapo Visor PC - Instalador Público para GitHub Releases (Inno Setup 6)
; NO incluye cameras.json ni go2rtc.yaml (cero credenciales ni datos personales).
#define AppName "Tapo Visor PC"
#define AppVersion "1.2.3"
#define AppPublisher "Tapo Visor PC"
#define RepoRoot "C:\Users\Geovani Nieto\.gemini\antigravity\scratch\tapo-visor-pc"
#define RuntimeRoot "C:\Users\Geovani Nieto\AppData\Local\TapoVisorPC"

[Setup]
AppId={{8F5E3B72-9A41-4C6D-B8A2-6D1F7E9C2A45}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\TapoVisorPC
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=TapoVisorPC_Public_Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile={#RepoRoot}\web\app.ico
UninstallDisplayIcon={app}\web\app.ico
CloseApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el Escritorio"; GroupDescription: "Accesos directos:"; Flags: checkedonce
Name: "startupicon"; Description: "Abrir automáticamente al iniciar Windows"; GroupDescription: "Inicio automático:"; Flags: unchecked

[Files]
; Código fuente limpio desde el repositorio
Source: "{#RepoRoot}\server.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\onvif_ptz.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\launch_app.pyw"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\stop_app.pyw"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\cameras.example.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\Iniciar_Tapo_Visor.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\Detener_Tapo_Visor.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#RepoRoot}\web\*"; DestDir: "{app}\web"; Flags: ignoreversion recursesubdirs createallsubdirs

; Binarios embebidos (go2rtc + Python) — NO se copian cameras.json ni go2rtc.yaml
Source: "{#RuntimeRoot}\bin\go2rtc_windows_amd64.exe"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "{#RuntimeRoot}\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__,*.pyc"

[Icons]
Name: "{autoprograms}\{#AppName}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launch_app.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\web\app.ico"; Comment: "Abrir visor de cámaras Tapo"
Name: "{autoprograms}\{#AppName}\Detener {#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\stop_app.pyw"""; WorkingDir: "{app}"; IconFilename: "shell32.dll"; IconIndex: 131; Comment: "Detener Tapo Visor PC"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launch_app.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\web\app.ico"; Tasks: desktopicon; Comment: "Abrir visor de cámaras Tapo"
Name: "{userstartup}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launch_app.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\web\app.ico"; Tasks: startupicon; Comment: "Abrir cámaras Tapo al iniciar Windows"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launch_app.pyw"""; WorkingDir: "{app}"; Description: "Abrir {#AppName} ahora"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""Get-Process -Name 'go2rtc_windows_amd64' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process | Where-Object {{ ($_.Name -like 'python*') -and ($_.CommandLine -like '*server.py*') }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}"""; Flags: runhidden; RunOnceId: "StopTapoVisor"

[Code]
procedure StopRunningApp();
var
  ResultCode: Integer;
begin
  Exec('powershell.exe',
    '-NoProfile -ExecutionPolicy Bypass -Command "Get-Process -Name ''go2rtc_windows_amd64'' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process | Where-Object { ($_.Name -like ''python*'') -and ($_.CommandLine -like ''*server.py*'') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningApp();
  Result := '';
end;
