; Inno Setup — GoSeller miễn phí (bản PC)
; Cài cho người dùng hiện tại (không cần quyền admin), luôn tạo biểu tượng
; ngoài Desktop, không có ô chọn (checkbox).
; Build: ISCC.exe installer.iss  ->  installer\GoSellerMienPhi-Setup-1.0.0.exe

#define MyAppName "GoSeller miễn phí"
#define MyAppVersion "1.0.0"
#define MyAppExeName "GoSellerMienPhi.exe"

[Setup]
AppId={{8F3A2C41-6B7D-4E52-9A10-60E11E12F001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=GoSeller miễn phí
DefaultDirName={localappdata}\Programs\GoSellerMienPhi
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer
OutputBaseFilename=GoSellerMienPhi-Setup-{#MyAppVersion}
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Luôn tạo biểu tượng Desktop (không qua trang chọn tác vụ).
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{userprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Mở {#MyAppName} ngay"; Flags: nowait postinstall skipifsilent
