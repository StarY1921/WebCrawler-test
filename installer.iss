; Inno Setup 安装包脚本（可选）。
; 构建机安装 Inno Setup 6 后执行：ISCC.exe installer.iss
; 产物：WebCrawler\installer\WebCrawler-setup-1.38.5.exe

#define MyAppName "星 STARRY"
#define MyAppVersion "1.38.5"
#define MyAppPublisher "WebCrawler"
#define MyAppExeName "STARRY.exe"

[Setup]
AppId={{5F0F6B7A-6F2E-4C8C-9A63-3AF5C1B2D8A7}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\WebCrawler
DefaultGroupName={#MyAppName}
OutputDir=WebCrawler\installer
OutputBaseFilename=STARRY-setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64
SetupIconFile=starry\starry.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标:"; Flags: unchecked

[Files]
; Build with tools/build_navigator.py --label starry-release in a fresh worktree.
Source: ".tmp\starry-release\dist\STARRY\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: ".tmp\starry-release\dist\STARRY\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: ".tmp\starry-release\dist\STARRY\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs
Source: ".tmp\starry-release\dist\STARRY\StarryUI\*"; DestDir: "{app}\StarryUI"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent
