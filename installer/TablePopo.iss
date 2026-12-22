#define MyAppName "Popo 桌面宠物"
#define MyAppEnName "TablePopo"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "yzhou-0524"
#define MyAppURL "https://github.com/yzhou-0524/TablePopo"
#define MyAppExeName "PopoDesktopPet.exe"

[Setup]
AppId={{8E5F2A6B-4C7D-49D1-B4F3-9A2E7C5D1B08}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\{#MyAppEnName}
DefaultGroupName={#MyAppName}
DisableWelcomePage=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PopoDesktopPet_Setup
SetupIconFile=..\build\installer_assets\popo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} ({#MyAppEnName})
WizardStyle=modern
WizardImageFile=..\build\installer_assets\wizard_side.bmp
WizardSmallImageFile=..\build\installer_assets\wizard_small.bmp
Compression=lzma2/ultra64
SolidCompression=yes
CloseApplications=force
CloseApplicationsFilter=*.exe

[Languages]
Name: "default"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupAppTitle=安装 {#MyAppName}
SetupWindowTitle=安装 {#MyAppName} {#MyAppVersion}
ButtonNext=下一步 >
ButtonInstall=一键安装
ButtonFinish=完成
ButtonCancel=取消
ButtonBack=< 上一步
WelcomeLabel1=欢迎领养 Popo 桌面宠物！
WelcomeLabel2=可爱的三岁山猫纹小猫 Popo 即将住进你的电脑桌面：%n%n  • 全身出镜陪你实时敲键盘、动鼠标%n  • 冬天穿橘棕小棉袄粘人贴贴，夏天趴地板拒抱%n  • 有小脾气（飞机耳）、爱温柔轻咬、会冲刺吃冻干%n%n点击「下一步」即可一键安装，无需管理员权限。
WizardSelectTasks=选择快捷方式与启动项
SelectTasksDesc=按需勾选以下便捷选项，然后直接点击「一键安装」：
SelectTasksLabel2=默认将自动安装到当前用户目录，卸载无残留：
WizardInstalling=正在把 Popo 请到你的桌面...
InstallingLabel=请稍候，正在快速释放文件...
FinishedHeadingLabel=Popo 已经准备好陪你工作啦！
FinishedLabelNoIcons=安装已完成，你可以随时打开 {#MyAppName}。
FinishedLabel=安装已完成！以后点击桌面上的「{#MyAppName}」图标即可唤醒她。
ClickFinish=点击「完成」关闭向导。
ExitSetupTitle=退出安装
ExitSetupMessage=Popo 还没安装完呢，确定要取消安装吗？

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式（推荐）"; GroupDescription: "快捷方式："
Name: "autostart"; Description: "开机自动启动 Popo 桌面宠物"; GroupDescription: "开机启动："; Flags: unchecked

[Files]
Source: "..\dist\PopoDesktopPet\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "PopoDesktopPet"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 Popo 桌面宠物"; Flags: nowait postinstall skipifsilent
