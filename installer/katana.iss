; Instalador do Katana (Inno Setup 7). Gere com:  .venv\Scripts\python.exe installer\build.py
;
; - Instala só para você, em %LOCALAPPDATA%\Programs\Katana: não pede administrador para o Katana.
; - VB-Cable (opcional, para o Microfone Limpo): vai junto, sem modificação, como a VB-Audio permite
;   (https://vb-audio.com/Services/licensing.htm). Só ele pede permissão de administrador, porque é um driver.
; - Desinstalar tira o programa e os atalhos. Suas configurações, replays e clipes ficam.

#ifndef AppVer
  #error Rode pelo installer\build.py (ele passa a versão e a pasta do build)
#endif
#ifndef Src
  #error Rode pelo installer\build.py
#endif

#ifndef Mutex
  ; o mesmo nome que o Katana usa (core\single.py): instalar com ele aberto é recusado
  #define Mutex "Local\KatanaApp"
#endif
#ifndef OutName
  #define OutName "Katana-Setup-v" + AppVer
#endif
#ifndef Cache
  ; só caches. O teste troca a pasta para não apagar os do seu Katana aberto
  #define Cache "{localappdata}\Katana"
#endif
#define VBKey "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\VB:VBCABLE {87459874-1236-4469}"
#define WV2 "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

[Setup]
; nunca mude o AppId: é por ele que o Windows sabe que uma versão nova substitui a antiga
AppId={{BF83D8F8-7EB1-4342-8D2F-54B7A124016C}
AppName=Katana
AppVersion={#AppVer}
AppVerName=Katana {#AppVer}
AppPublisher=Samurai
AppPublisherURL=https://github.com/samurai-rj/Katana
AppSupportURL=https://github.com/samurai-rj/Katana/issues
AppUpdatesURL=https://github.com/samurai-rj/Katana/releases
VersionInfoVersion={#AppVer}.0
VersionInfoDescription=Instalador do Katana
VersionInfoProductName=Katana
DefaultDirName={autopf}\Katana
DefaultGroupName=Katana
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
AppMutex={#Mutex}
SetupMutex=KatanaSetup
CloseApplications=no
UninstallDisplayName=Katana
UninstallDisplayIcon={app}\Katana.exe
SetupIconFile=..\assets\katana.ico
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename={#OutName}

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[CustomMessages]
pt.VBTask=Instalar o VB-Cable, o cabo de áudio virtual que o Microfone Limpo usa (pede permissão de administrador e reiniciar o PC)
pt.VBGroup=VB-Cable (da VB-Audio, www.vb-cable.com; é donationware: se for útil, apoie o autor):
pt.VBRun=Instalando o VB-Cable... (pode parecer travado por alguns segundos)
pt.VBFail=O VB-Cable não foi instalado (%1).%n%nO Katana funciona sem ele; só o Microfone Limpo precisa. Dá para instalar depois em www.vb-cable.com.
pt.VBDone=VB-Cable instalado. Reinicie o PC para ele aparecer no Windows.%nO VB-Cable é da VB-Audio (www.vb-cable.com) e é donationware: se for útil, apoie o autor.
pt.NoWV2=Este Windows não tem o "Microsoft Edge WebView2", que o Katana usa para mostrar a janela.%n%nO Windows 11 já vem com ele. No Windows 10, baixe o "Evergreen Bootstrapper" no site da Microsoft (developer.microsoft.com/microsoft-edge/webview2) e instale.%n%nContinuar a instalação do Katana mesmo assim?
pt.Desk=Criar um atalho na área de trabalho
pt.Run=Abrir o Katana agora
pt.Keep=O Katana foi removido.%n%nSuas configurações (%APPDATA%\Katana), replays (Katana Replays) e clipes (Katana Clipes) continuam no PC. Apague essas pastas à mão se não quiser mais.

[Tasks]
Name: "desktopicon"; Description: "{cm:Desk}"; Flags: unchecked
Name: "vbcable"; Description: "{cm:VBTask}"; GroupDescription: "{cm:VBGroup}"; Check: not VBCableInstalled

[InstallDelete]
; sobras de uma versão anterior (bibliotecas que saíram) não ficam misturadas com as novas
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Src}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\vendor\vbcable\pack46\*"; DestDir: "{tmp}\vbcable"; Flags: dontcopy

[Icons]
Name: "{group}\Katana"; Filename: "{app}\Katana.exe"
Name: "{autodesktop}\Katana"; Filename: "{app}\Katana.exe"; Tasks: desktopicon
; quem usava "Abrir com o Windows" na versão do zip: o atalho passa a apontar para a pasta nova
Name: "{userstartup}\Katana"; Filename: "{app}\Katana.exe"; Parameters: "--tray"; WorkingDir: "{app}"; Check: StartupWasOn

[Run]
Filename: "{app}\Katana.exe"; Description: "{cm:Run}"; Flags: nowait postinstall skipifsilent
; atualização pelo próprio Katana (/KATANAUPDATE=show ou tray): abre de novo do jeito que estava
Filename: "{app}\Katana.exe"; Parameters: "{code:RelaunchArgs}"; Flags: nowait; Check: IsKatanaUpdate

[UninstallDelete]
Type: files; Name: "{userstartup}\Katana.lnk"
; só caches (pedaços de vídeo dos últimos minutos e miniaturas); seus clipes ficam em "Katana Clipes"
Type: filesandordirs; Name: "{#Cache}"

[Code]
var
  VBNow: Boolean;

function VBCableInstalled: Boolean;
begin
  Result := RegKeyExists(HKLM64, '{#VBKey}') or RegKeyExists(HKLM32, '{#VBKey}')
            or FileExists(ExpandConstant('{commonpf64}\VB\CABLE\VBCABLE_Setup_x64.exe'));
end;

function StartupWasOn: Boolean;
begin
  Result := FileExists(ExpandConstant('{userstartup}\Katana.lnk'));
end;

function HasWebView2: Boolean;
var
  V: String;
begin
  Result := (RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{#WV2}', 'pv', V) and (V <> '') and (V <> '0.0.0.0'))
         or (RegQueryStringValue(HKLM64, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{#WV2}', 'pv', V) and (V <> '') and (V <> '0.0.0.0'))
         or (RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{#WV2}', 'pv', V) and (V <> '') and (V <> '0.0.0.0'));
end;

const
  SYNCHRONIZE = $00100000;

function OpenProcess(Access: DWORD; Inherit: BOOL; Pid: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(H: THandle; Ms: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(H: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';

function IsKatanaUpdate: Boolean;
begin
  Result := ExpandConstant('{param:KATANAUPDATE|}') <> '';
end;

function RelaunchArgs(Param: String): String;
begin
  if ExpandConstant('{param:KATANAUPDATE|}') = 'tray' then
    Result := '--tray --updated'
  else
    Result := '--updated';
end;

{ a atualização começa com o Katana ainda saindo: espera ele fechar (até 60 s) antes de copiar os arquivos }
procedure WaitKatana;
var
  Pid: Integer;
  H: THandle;
begin
  Pid := StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0);
  if Pid <= 0 then
    Exit;
  H := OpenProcess(SYNCHRONIZE, False, Pid);
  if H <> 0 then
  begin
    WaitForSingleObject(H, 60000);
    CloseHandle(H);
  end;
end;

function InitializeSetup: Boolean;
begin
  WaitKatana;
  Result := True;
  if not HasWebView2 and not WizardSilent then
    Result := MsgBox(CustomMessage('NoWV2'), mbConfirmation, MB_YESNO) = IDYES;
end;

procedure InstallVBCable;
var
  Code: Integer;
  Exe: String;
begin
  WizardForm.StatusLabel.Caption := CustomMessage('VBRun');
  ExtractTemporaryFiles('{tmp}\vbcable\*');
  Exe := ExpandConstant('{tmp}\vbcable\VBCABLE_Setup_x64.exe');
  if not ShellExec('runas', Exe, '-i -h', ExpandConstant('{tmp}\vbcable'), SW_SHOW, ewWaitUntilTerminated, Code) then
  begin
    if Code = 1223 then
      SuppressibleMsgBox(FmtMessage(CustomMessage('VBFail'), ['você não deu a permissão do Windows']), mbInformation, MB_OK, IDOK)
    else
      SuppressibleMsgBox(FmtMessage(CustomMessage('VBFail'), [SysErrorMessage(Code)]), mbInformation, MB_OK, IDOK);
    Exit;
  end;
  if VBCableInstalled then
    VBNow := True
  else
    SuppressibleMsgBox(FmtMessage(CustomMessage('VBFail'), ['o instalador da VB-Audio terminou sem instalar']), mbInformation, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('vbcable') then
    InstallVBCable;
end;

function NeedRestart: Boolean;
begin
  Result := VBNow;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and VBNow then
    WizardForm.FinishedLabel.Caption := WizardForm.FinishedLabel.Caption + #13#10#13#10 + CustomMessage('VBDone');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
    MsgBox(ExpandConstant(CustomMessage('Keep')), mbInformation, MB_OK);
end;
