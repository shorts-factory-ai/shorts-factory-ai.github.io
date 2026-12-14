# 🔄 Arquitetura Técnica: Auto-Updater Silencioso em Segundo Plano (Download em Disco, Validação PE e Fallback Resiliente)

Este documento descreve a arquitetura ponta a ponta do subsistema de **Atualização Silenciosa em Segundo Plano (*Silent Background Auto-Updater*)** do **Shorts Factory AI / Seletor de Conteúdo**, detalhando desde a publicação automatizada dos instaladores no GitHub Releases (`.github/workflows/release.yml` e `setup_script.iss`), passando pela máquina de estados assíncrona com *streaming* em disco e validação binária (`VersionChecker.h`/`.cpp`), até a notificação estritamente pós-conclusão, UX adaptativa e encerramento gracioso (`CustomTitleBar.h`/`.cpp`, `UpdateDialog.h`/`.cpp` e `gui_main.cpp`).

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Distribuição Pública & CI/CD** | **GitHub Actions (`.github/workflows/release.yml`) + Repositório Público de Distribuição** | A cada tag `v*`, injeta a versão em `VersionChecker.cpp` e `setup_script.iss`, compila o Inno Setup e publica `Instalador_Seletor_v<ver>.exe` + cópia canônica `Instalador_Seletor_Setup.exe` no repositório público. |
| **Isolamento de Releases Auxiliares** | **Flag `--latest=false` na tag de pesos IA (`models-v1`)** | Impede que a publicação do mirror de modelos ONNX (SigLIP 2) sobrescreva o endpoint `/releases/latest` consumido pelo `VersionChecker`. |
| **Rede Assíncrona sem *Threads* Extras** | **`wxWebRequest` sobre Backend Nativo `WinHTTP` (`wxWebSessionBackendWinHTTP`)** | Roda I/O de rede no *event loop* nativo do Windows utilizando os certificados SSL do próprio SO (sem depender de `cacert.pem`), mantendo a UI 100% responsiva e livre de travamentos. |
| **Máquina de Estados Silenciosa** | **FSM em 2 Fases (`CheckingMetadata` ➔ `DownloadingInstaller`)** | Garante silêncio total durante a transferência: o callback da UI (`m_callback`) **só é disparado** nos estados terminais (`ReadyToInstall`, `DownloadFailed`, sem atualização ou falha na checagem). |
| **Parser de Assets JSON *Zero-Dependency*** | **Varredura por Profundidade de Chaves (*Brace-Depth Scanner*)** | Isola objetos de primeiro nível dentro de `"assets": [...]` ignorando o subobjeto aninhado `"uploader"`, evitando capturar campos errados e priorizando `Instalador_Seletor_Setup.exe` ➔ `Instalador_Seletor_v*.exe` ➔ fallback canônico. |
| **Download de Baixo Consumo de RAM** | **Streaming Direto para Disco (`wxWebRequest::Storage_File`)** | Grava pacotes de centenas de MB/GB diretamente em arquivo temporário do SO em vez de bufferizar em memória (`Storage_Memory`), evitando *Out-Of-Memory* em máquinas com pouca RAM. |
| **Validação de Integridade *Low-Level*** | **HTTP `200` + Tamanho Exato (`expectedSize` / piso `10 MB`) + Magic Number PE (`'M', 'Z'`)** | Bloqueia páginas HTML de erro, respostas truncadas ou arquivos corrompidos antes de notificar ou executar o instalador. |
| **Promoção Atômica & Diretório Gravável** | **`MoveFileExW(..., MOVEFILE_COPY_ALLOWED)` + Fallback `CopyFileW` ➔ `.tmp` ➔ `MoveFileExW`** | Move o arquivo em $O(1)$ no mesmo volume (ou copia atomicamente se o WinHTTP retiver *handle* aberto ou entre discos), gravando em `<app>\updates\` com *probe* de escrita e fallback automático para `%LOCALAPPDATA%\Shorts Factory AI\updates\`. |
| **Cache Local & *Housekeeping*** | **Reuso Instantâneo + Limpeza de Versões Obsoletas (`<= CURRENT_VERSION`)** | Se o usuário clicar em *"Instalar Depois"*, o próximo startup valida o `.exe` em cache e notifica instantaneamente sem baixar novamente; após atualizar, instaladores antigos e `.tmp` são removidos automaticamente. |
| **UX Adaptativa & Encerramento Gracioso** | **Código Modal `ID_INSTALL_LAUNCHED` + `ShellExecuteW` + `BackgroundTagger::stop()` + `SaveSessionNow(true)`** | No desfecho `ReadyToInstall`, salva a sessão, para workers, inicia o Inno Setup e fecha `gui_seletor.exe` (`Close(true)`); em `DownloadFailed` (ou falha de lançamento), abre `https://shorts-factory-ai.github.io/` via `wxLaunchDefaultBrowser`. |

---

## 2. Diagrama de Fluxo Ponta a Ponta

```mermaid
flowchart TD
    subgraph CICD["1. Publicacao CI/CD (release.yml & setup_script.iss)"]
        TAG["Push de tag vX.Y.Z"] --> INJECT["Injeta CURRENT_VERSION em VersionChecker.cpp\ne MyAppVersion em setup_script.iss"]
        INJECT --> INNO["Compila Inno Setup\n• Instalador_Seletor_vX.Y.Z.exe\n• Instalador_Seletor_Setup.exe"]
        INNO --> PUB["Publica no Repo Publico (/releases/latest)\n(Tag models-v1 isolada com --latest=false)"]
    end

    subgraph CHECK["2. Startup Silencioso e Metadados (gui_main.cpp & VersionChecker.cpp)"]
        START["SeletorFrame::CallAfter()\nSino apagado / Sem pop-up"] --> CLEAN["CleanupOldInstallers()\nRemove .tmp e versoes <= CURRENT_VERSION"]
        CLEAN --> META["GET /releases/latest (WinHTTP)\nFase: CheckingMetadata"]
        META --> NEWER{"HTTP 200 e\nremote > CURRENT_VERSION?"}
        NEWER -->|"Nao / Erro"| SILENT_OFF["SetUpdateAvailable(false)\n(Nao exibe pop-up no startup)"]
        NEWER -->|"Sim"| ASSET["ExtractInstallerAsset()\nExtrai URL direta + expectedSize"]
        ASSET --> CACHE{"Cache valido em\nupdates/Instalador_Seletor_v*.exe?"}
    end

    subgraph DL["3. Download em Disco e Validacao PE (VersionChecker.cpp)"]
        START_DL["StartSilentDownload()\nwxWebRequest::Storage_File\nFase: DownloadingInstaller\n(UI continua 100% silenciosa)"]
        START_DL --> DL_OK{"State_Completed +\nHTTP 200?"}
        DL_OK -->|"Nao / State_Failed"| FAIL_STATE["downloadState = DownloadFailed"]
        DL_OK -->|"Sim"| VAL["ValidateInstallerFile()\n• size == expectedSize (ou >= 10 MB)\n• Magic Number PE: 'M', 'Z'"]
        VAL -->|"Invalido"| FAIL_STATE
        VAL -->|"Valido"| PROMOTE["PromoteTempFileToTarget()\nMoveFileExW / CopyFileW -> .tmp -> Rename\n+ Revalidacao final"]
        PROMOTE -->|"Falha I/O"| FAIL_STATE
        PROMOTE -->|"OK"| READY_STATE["downloadState = ReadyToInstall\nlocalInstallerPath preenchido"]
    end

    subgraph UX["4. Notificacao Pos-Conclusao e Execucao (CustomTitleBar, UpdateDialog & gui_main)"]
        NOTIFY["Callback disparado na UI\n• CustomTitleBar::SetUpdateAvailable(true, ver, ready)\n• SeletorFrame::ShowUpdateDialog()"]
        BTN_READY{"downloadState == ReadyToInstall\ne IsInstallerReady()?"}
        ACT_INST["Botao: Instalar Atualizacao Agora\n1. BackgroundTagger::get().stop()\n2. SaveSessionNow(true)\n3. ShellExecuteW(localInstallerPath)"]
        EXEC_OK{"ShellExecuteW > 32?"}
        CLOSE_APP["EndModal(ID_INSTALL_LAUNCHED)\n-> SeletorFrame::Close(true)\n-> OnCloseWindow() cancela e encerra"]
        ACT_WEB["Botao: Baixar pelo Site Oficial\n(ou Fallback se ShellExecuteW falhar)\nwxLaunchDefaultBrowser(landing page)"]
    end

    PUB -. "Consumido no startup" .-> META
    CACHE -->|"Sim (0 bytes baixados)"| READY_STATE
    CACHE -->|"Nao"| START_DL
    READY_STATE --> NOTIFY
    FAIL_STATE --> NOTIFY
    NOTIFY --> BTN_READY
    BTN_READY -->|"Sim"| ACT_INST --> EXEC_OK
    EXEC_OK -->|"Sim"| CLOSE_APP
    EXEC_OK -->|"Nao"| ACT_WEB
    BTN_READY -->|"Nao (DownloadFailed)"| ACT_WEB
```

---

## 3. Camada 1: Pipeline de Release CI/CD e Empacotamento (`release.yml` & `setup_script.iss`)

### 3.1. Sincronização Automática de Versão e Assets Públicos
Em [.github/workflows/release.yml](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/.github/workflows/release.yml):
1. **Etapa 6 ([L144-L150](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/.github/workflows/release.yml#L144-L150)):** antes da compilação C++, substitui `CURRENT_VERSION` em `VersionChecker.cpp` pela versão limpa da tag Git (`v3.0.6` ➔ `3.0.6`), garantindo alinhamento exato entre o binário compilado e a release publicada.
2. **Etapa 6.5 ([L164-L221](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/.github/workflows/release.yml#L164-L221)):** cria/atualiza o mirror de modelos ONNX (`models-v1`) sempre com `--latest=false` ([L200](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/.github/workflows/release.yml#L200)), preservando `/releases/latest` exclusivamente para instaladores do aplicativo.
3. **Etapas 7 e 10 ([L230-L251](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/.github/workflows/release.yml#L230-L251), [L305-L318](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/.github/workflows/release.yml#L305-L318)):** compila `Instalador_Seletor_v<ver>.exe` via Inno Setup, duplica como `Instalador_Seletor_Setup.exe` (URL canônica permanente) e publica ambos no repositório público `Jacsonrn/Automatizador-Videos--Youtube--Tiktok-Distribui-o`.

### 3.2. Configuração de Atualização sem UAC e Limpeza no Desinstalador
Em [setup_script.iss](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/setup_script.iss):
* **Instalação em Espaço de Usuário ([L22-L24](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/setup_script.iss#L22-L24)):** `DefaultDirName={localappdata}\Shorts Factory AI` com `PrivilegesRequired=lowest` permite que tanto o download em `{app}\updates` quanto a atualização pelo Inno Setup rodem sem exigir elevação de administrador (UAC).
* **Proteção de Processos Abertos ([L27-L29](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/setup_script.iss#L27-L29)):** `CloseApplications=yes` + `CloseApplicationsFilter=*gui_seletor.exe*` atua como rede de segurança adicional caso o app ainda esteja finalizando seu encerramento.
* **Desinstalação Limpa ([L63-L70](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/setup_script.iss#L63-L70)):** `[UninstallDelete]` remove `{app}\updates` juntamente com `{app}\cache` e arquivos temporários.

---

## 4. Camada 2: Máquina de Estados Assíncrona, Download em Disco e Integridade (`VersionChecker`)

### 4.1. Contratos de Estado e Estrutura `UpdateInfo`
Em [VersionChecker.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.h#L9-L29), o enum `UpdateDownloadState` modela o ciclo de vida visível para a UI:
* `None`: nenhuma atualização disponível (ou checagem ainda não concluída).
* `Downloading`: estado interno durante transferência silenciosa (nunca exposto ao callback).
* `ReadyToInstall`: instalador presente no disco, validado e pronto para execução imediata.
* `DownloadFailed`: nova versão confirmada no GitHub, mas o download automático ou a validação/gravação local falhou (aciona fallback para o site oficial).

### 4.2. Fase 1 — Checagem de Metadados, Extração Segura de Asset e Cache
Em [VersionChecker.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L96-L230):
1. **`CheckForUpdates()` ([L96-L139](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L96-L139)):** chama `Cancel()` para higienizar qualquer ciclo anterior, roda `CleanupOldInstallers()`, configura `wxWebSessionBackendWinHTTP` (fallback `GetDefault()` + `cacert.pem`) e dispara `REQ_ID_CHECK_METADATA` para `/releases/latest`.
2. **`ExtractInstallerAsset()` ([L398-L472](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L398-L472)):** percorre o array `"assets"` contando abertura/fechamento de chaves (`depth`) fora de strings com escape, isolando cada objeto de asset sem colidir com o subobjeto `"uploader"`. Atribui prioridade `2` para `Instalador_Seletor_Setup.exe`, `1` para `Instalador_Seletor_v*.exe` e `0` para qualquer `.exe`, extraindo `"browser_download_url"` e `"size"`. Caso não haja assets parseáveis, monta a URL canônica da tag (`expectedSize = 0`).
3. **Atalho de Cache ([L200-L211](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L200-L211)):** verifica se `updates/Instalador_Seletor_v<cleanTag>.exe` já existe e passa em `ValidateInstallerFile()`; em caso positivo, transita direto para `ReadyToInstall` sem tráfego adicional de rede.

### 4.3. Fase 2 — Streaming em Disco, Validação Binária e Promoção Atômica
Em [VersionChecker.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L232-L396):
1. **`StartSilentDownload()` ([L232-L259](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L232-L259)):** cria `REQ_ID_DOWNLOAD_INSTALLER` com `m_downloadRequest.SetStorage(wxWebRequest::Storage_File)`. O wxWidgets 3.2 grava o corpo da resposta em um arquivo temporário em `%TEMP%` e expõe o caminho via `resp.GetDataFile()` somente dentro de `State_Completed`.
2. **`ValidateInstallerFile()` ([L317-L339](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L317-L339)):** verifica existência de arquivo regular, valida `actualSize == expectedSize` (quando conhecido via JSON) ou `actualSize >= 10 MB` (`MIN_INSTALLER_BYTES`, [L21](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L21)) e inspeciona os 2 primeiros bytes exigindo o cabeçalho Windows PE (`'M', 'Z'`).
3. **`PromoteTempFileToTarget()` ([L34-L62](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L34-L62)):** tenta `MoveFileExW(..., MOVEFILE_REPLACE_EXISTING | MOVEFILE_COPY_ALLOWED)` (instantâneo em $O(1)$ no mesmo volume); se o backend mantiver *handle* aberto sobre o temporário, executa fallback `CopyFileW` para `.tmp` seguido de `MoveFileExW` atômico para o destino final, e revalida o destino antes de liberar `m_downloadRequest` (que apaga o temporário do `%TEMP%`).
4. **`GetUpdatesDirUtf8()` & `CleanupOldInstallers()` ([L341-L396](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp#L341-L396)):** testa permissão real de escrita via `.write_probe.tmp` em `<app>\updates` com fallback para `%LOCALAPPDATA%\Shorts Factory AI\updates\`, e limpa arquivos `.tmp` órfãos e `Instalador_Seletor_v*.exe` cuja versão não seja mais nova que `CURRENT_VERSION`.

---

## 5. Camada 3: Notificação Pós-Conclusão, UX Adaptativa e Encerramento Gracioso

### 5.1. Sino de Notificações (`CustomTitleBar`)
Em [CustomTitleBar.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/CustomTitleBar.cpp#L213-L230), `SetUpdateAvailable(bool available, const std::string& version, bool readyToInstall)` acende a badge vermelha **somente** após o callback final do `VersionChecker`, diferenciando o *tooltip*:
* **`readyToInstall == true`:** `"Atualização vX.Y.Z pronta para instalar! Clique para instalar agora."`
* **`readyToInstall == false`:** `"Nova versão (vX.Y.Z) disponível! Clique para baixar pelo site."`

### 5.2. Diálogo Adaptativo e Dupla Segurança (`UpdateDialog`)
Em [UpdateDialog.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/UpdateDialog.cpp#L24-L216):
* **`IsInstallerReady()` ([L24-L27](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/UpdateDialog.cpp#L24-L27)):** revalida o binário no disco tanto ao abrir o diálogo quanto no instante do clique no botão principal — protegendo contra remoção externa do `.exe` entre a notificação e o clique.
* **Estado `ReadyToInstall`:** título `"🚀 Atualização Pronta para Instalar!"`, subtítulo verde de confirmação, botões `"Instalar Depois"` e **`"⚡ Instalar Atualização Agora"`**. Ao clicar:
  1. Invoca `m_onBeforeInstall()`.
  2. Executa `ShellExecuteW(NULL, L"open", wPath.wc_str(), NULL, NULL, SW_SHOWNORMAL)` ([L195](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/UpdateDialog.cpp#L195)).
  3. Se `(INT_PTR)hRes > 32`, encerra o modal com `EndModal(ID_INSTALL_LAUNCHED)`.
  4. Se `ShellExecuteW` falhar (ex.: bloqueio de política/antivírus), exibe aviso claro e aciona `OpenFallbackWebsite()` automaticamente ([L206-L215](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/UpdateDialog.cpp#L206-L215)).
* **Estado `DownloadFailed`:** título `"🚀 Nova Versão Disponível!"`, aviso âmbar informando a indisponibilidade do download automático, botões `"Lembrar Mais Tarde"` e **`"🌐 Baixar pelo Site Oficial"`**, abrindo `https://shorts-factory-ai.github.io/`.

### 5.3. Orquestração, Encerramento Gracioso e Cancelamento (`gui_main.cpp`)
Em [gui_main.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp):
* **Startup ([L402-L414](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp#L402-L414)):** agenda `m_versionChecker.CheckForUpdates(...)` via `CallAfter`; o sino e o pop-up só são ativados quando `info.hasUpdate == true` no callback final.
* **Fluxo Unificado (`ShowUpdateDialog()`, [L1171-L1182](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp#L1171-L1182)):** usado tanto na notificação automática quanto ao clicar no sino ([L182-L184](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp#L182-L184)). Injeta o callback `onBeforeInstall` que executa `BackgroundTagger::get().stop()` + `SaveSessionNow(true)` e, ao receber `UpdateDialog::ID_INSTALL_LAUNCHED`, chama `Close(true)` para liberar `gui_seletor.exe` ao Inno Setup.
* **Cancelamento Seguro ao Fechar (`OnCloseWindow()`, [L1184-L1192](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp#L1184-L1192)):** executa `m_versionChecker.Cancel()` e `BackgroundTagger::get().stop()` antes do flush final de sessão — ambos idempotentes e seguros mesmo se o app for fechado durante um download ativo.

---

## 6. Matriz de Estados e Cenários de Falha (Resiliência)

| Cenário / Evento | Estado Interno (`VersionChecker`) | Sino & Pop-up | Ação do Botão Principal / Recuperação |
| :--- | :--- | :--- | :--- |
| **Versão atual já é a mais recente** | `Idle` (`None`) | Sino apagado; sem pop-up | Clique no sino exibe *"Você está atualizado!"* |
| **Sem internet / erro ao consultar `/releases/latest`** | `Idle` (`checkFailed = true`) | Sino apagado; sem pop-up | Clique no sino exibe *"Falha na Verificação"* |
| **Nova versão detectada (download em andamento)** | `DownloadingInstaller` (`Downloading`) | Sino apagado; sem pop-up (100% invisível) | Se usuário clicar no sino antes de terminar, mantém estado neutro até concluir |
| **Download concluído + HTTP 200 + tamanho + PE `'M','Z'` válidos** | `Idle` (`ReadyToInstall`) | Sino acende (*"pronta para instalar"*) + abre `UpdateDialog` | **`⚡ Instalar Atualização Agora`** ➔ para workers, salva sessão, lança `.exe` e fecha app |
| **Instalador já presente e válido em `updates/` (sessão anterior)** | `Idle` (`ReadyToInstall`) | Sino acende + abre `UpdateDialog` imediatamente (0 bytes baixados) | Reutiliza `.exe` em cache sem novo download |
| **Falha de rede no download, HTTP != 200, tamanho divergente ou PE inválido** | `Idle` (`DownloadFailed`) | Sino acende (*"baixar pelo site"*) + abre `UpdateDialog` | **`🌐 Baixar pelo Site Oficial`** ➔ abre `https://shorts-factory-ai.github.io/` |
| **Arquivo apagado da pasta `updates/` antes do clique ou erro em `ShellExecuteW`** | `ReadyToInstall` ➔ falha em `IsInstallerReady()` / `ShellExecuteW` | Aviso modal de fallback | Abre automaticamente `https://shorts-factory-ai.github.io/` |
| **Usuário fecha janela no `X` durante o download** | `Cancel()` (`m_cancelled = true`) | Nenhum callback disparado | Aborta `wxWebRequest`, descarta arquivo temporário em `%TEMP%` e encerra sem travar |

---

## 7. Mapeamento dos Arquivos da Arquitetura

* **[VersionChecker.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.h) & [VersionChecker.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/VersionChecker.cpp):** Máquina de estados assíncrona sobre `wxWebRequest`/WinHTTP, parser *brace-depth* de `"assets"`, *streaming* `Storage_File`, validação binária PE (`ValidateInstallerFile`), promoção atômica (`PromoteTempFileToTarget`), cache em `updates/`, limpeza de instaladores obsoletos (`CleanupOldInstallers`) e cancelamento seguro (`Cancel`).
* **[UpdateDialog.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/UpdateDialog.h) & [UpdateDialog.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/UpdateDialog.cpp):** Diálogo modal adaptativo (`ReadyToInstall` vs `DownloadFailed`), revalidação `IsInstallerReady()`, execução via `ShellExecuteW` com retorno `ID_INSTALL_LAUNCHED` e fallback gracioso para `https://shorts-factory-ai.github.io/`.
* **[CustomTitleBar.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/CustomTitleBar.h) & [CustomTitleBar.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/CustomTitleBar.cpp):** Controle da badge e *tooltip* contextual do sino de notificações (`SetUpdateAvailable`).
* **[gui_main.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp):** Disparo silencioso no startup (`CallAfter`), abertura unificada `SeletorFrame::ShowUpdateDialog()`, encerramento gracioso (`BackgroundTagger::get().stop()`, `SaveSessionNow(true)`, `Close(true)`) e cancelamento em `OnCloseWindow()`.
* **[setup_script.iss](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/setup_script.iss) & [.github/workflows/release.yml](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/.github/workflows/release.yml):** Empacotamento Inno Setup sem UAC (`PrivilegesRequired=lowest`, `CloseApplications=yes`, remoção de `{app}\updates` em `[UninstallDelete]`) e pipeline CI/CD de sincronização de versão + publicação pública isolada da tag `models-v1`.
