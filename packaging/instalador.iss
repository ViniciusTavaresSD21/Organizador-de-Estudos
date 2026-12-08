; Inno Setup 6 — gera o instalador. Pré-requisito: executar build.bat (gera dist\OrganizadorDeEstudos).
[Setup]
AppName=Organizador de Estudos
AppVersion=1.0.0
AppPublisher=Organizador de Estudos
DefaultDirName={autopf}\OrganizadorDeEstudos
DefaultGroupName=Organizador de Estudos
OutputDir=..\dist-instalador
OutputBaseFilename=Instalador-OrganizadorDeEstudos-1.0.0
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
UninstallDisplayName=Organizador de Estudos
; Os dados do usuário ficam em %LOCALAPPDATA%\OrganizadorDeEstudos e NÃO são apagados ao desinstalar.

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; Flags: unchecked
Name: "autostart"; Description: "Iniciar com o Windows (permite lembretes e backup diário logo ao ligar o computador)"; Flags: unchecked

[Files]
Source: "..\dist\OrganizadorDeEstudos\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Organizador de Estudos"; Filename: "{app}\OrganizadorDeEstudos.exe"
Name: "{autodesktop}\Organizador de Estudos"; Filename: "{app}\OrganizadorDeEstudos.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "OrganizadorDeEstudos"; ValueData: """{app}\OrganizadorDeEstudos.exe"""; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\OrganizadorDeEstudos.exe"; Description: "Abrir o Organizador de Estudos"; Flags: nowait postinstall skipifsilent
