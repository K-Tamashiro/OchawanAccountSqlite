; Inno Setup script for お茶碗勘定 (Ochawan Account)
; Requires PyInstaller output in ..\dist\OchawanAccount\

#define MyAppName "お茶碗勘定 (Ochawan Account)"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "シマウマソフト Tamayan"
#define MyAppURL "https://note.com/thinker_tamayan"
#define MyAppSupportURL "https://github.com/K-Tamashiro/OchawanAccountSqlite"
#define MyAppExeName "OchawanAccount.exe"

[Setup]
AppId={{C6B4A2E7-4F81-4D9E-B3A5-9E71D4C82F04}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppSupportURL}
AppUpdatesURL={#MyAppSupportURL}/releases
DefaultDirName={autopf}\OchawanAccount
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\Release
OutputBaseFilename=OchawanAccount-Setup-{#MyAppVersion}
SetupIconFile=..\ochawan\favicon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[Tasks]
Name: "desktopicon"; Description: "デスクトップにアイコンを作成する"; GroupDescription: "追加タスク:"

[Files]
Source: "..\dist\OchawanAccount\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\はじめに (README)"; Filename: "{app}\README.txt"
Name: "{group}\ライセンス (AGPL-3.0)"; Filename: "{app}\LICENSE.txt"
Name: "{group}\アンインストール"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{#MyAppName} を今すぐ起動する"; Flags: nowait postinstall skipifsilent
