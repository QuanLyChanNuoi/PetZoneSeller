; Inno Setup — PetZoneSeller (bản PC)
; Đổi tên từ "GoSeller miễn phí" ở v2.3.0: giữ nguyên AppId nên cài
; đè/nâng cấp tại chỗ; dữ liệu cũ được app tự sao chép sang
; %APPDATA%\PetZoneSeller\ ở lần chạy đầu (không xóa thư mục cũ).
; Cài cho người dùng hiện tại (không cần quyền admin), luôn tạo biểu tượng
; ngoài Desktop, không có ô chọn (checkbox).
; Build: ISCC.exe installer.iss  ->  installer\PetZoneSeller-Setup-2.3.0.exe

#define MyAppName "PetZoneSeller"
#define MyAppVersion "2.3.0"
#define MyAppExeName "PetZoneSeller.exe"

[Setup]
AppId={{8F3A2C41-6B7D-4E52-9A10-60E11E12F001}
AppName={#MyAppName}
AppVerName={#MyAppName} {#MyAppVersion}
AppVersion={#MyAppVersion}
AppPublisher=PetZoneSeller
DefaultDirName={localappdata}\Programs\PetZoneSeller
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer
OutputBaseFilename=PetZoneSeller-Setup-{#MyAppVersion}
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

[InstallDelete]
; Dọn dấu vết tên cũ khi nâng cấp: exe cũ trong thư mục cài (cùng
; AppId nên thư mục cài cũ được dùng lại) và lối tắt tên cũ.
Type: files; Name: "{app}\GoSellerMienPhi.exe"
Type: files; Name: "{userdesktop}\GoSeller miễn phí.lnk"
Type: files; Name: "{userprograms}\GoSeller miễn phí.lnk"
Type: files; Name: "{userprograms}\GoSeller miễn phí\GoSeller miễn phí.lnk"
Type: dirifempty; Name: "{userprograms}\GoSeller miễn phí"

[Icons]
; Luôn tạo biểu tượng Desktop (không qua trang chọn tác vụ).
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{userprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Mở {#MyAppName} ngay"; Flags: nowait postinstall skipifsilent
