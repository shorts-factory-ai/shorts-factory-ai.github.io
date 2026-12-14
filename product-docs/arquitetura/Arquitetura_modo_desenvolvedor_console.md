# 🛠️ Arquitetura Técnica: Modo Desenvolvedor Protegido por Senha e Ocultação Segura do Console (Subsistema GUI, `CreateProcessMsixSafeA` e Replay de Logs)

Este documento descreve a arquitetura ponta a ponta do subsistema de **Ocultação Segura do Console e Modo Desenvolvedor Protegido por Senha** do **Shorts Factory AI / Seletor de Conteúdo**, detalhando desde a migração do executável para o subsistema gráfico do Windows (`Makefile`), resolução segura de diretórios e APIs Wide/Unicode (`AppPaths`, `DevModeManager.h`/`.cpp`), proteção criptográfica da senha (`sha256.h` e `tools/gerar_hash_dev.py`), centralização de subprocessos sem *console flashing* (`PythonBridge.h`/`.cpp`, `BackgroundTagger.cpp` e `WinProcessHelper.h`), blindagem de scripts Python (`upload_youtube_core.pyx`), até o menu de configurações na barra superior (`CustomTitleBar.h`/`.cpp` e `gui_main.cpp`).

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Subsistema do Executável** | **Flag `-mwindows` (`IMAGE_SUBSYSTEM_WINDOWS_GUI`) no `Makefile`** | Elimina a criação automática do console pelo Windows no startup (zero *flash* de janela preta) e evita dependências frágeis de `ShowWindow(SW_HIDE)` no Windows Terminal (`wt.exe`). |
| **Resolução de Paths & Unicode** | **`AppPaths::DataDir() / "logs"` + `std::filesystem::path` + `CreateFileW` / `_wfreopen_s`** | Garante gravação em diretório gravável independente do `current_path` (incluindo MSIX via `%LOCALAPPDATA%`), com fallback automático para `%TEMP%\Shorts Factory AI\logs` e depois `NUL`, suportando caminhos com acentos e espaços. |
| **Blindagem de Encoding Python** | **`PYTHONUTF8=1` + `PYTHONIOENCODING=utf-8:replace` via `_wputenv_s` + `SetEnvironmentVariableW`** | Quando `stdout` é redirecionado para arquivo ou `NUL` no Windows, o Python faz fallback para `cp1252` e lança `UnicodeEncodeError` ao imprimir emojis/acentos. Configurar no processo pai protege 100% dos subprocessos sem alterar scripts `.py`/`.pyx`. |
| **Autenticação Exclusiva por Senha** | **SHA-256 Iterado (100.000 rodadas) + Salt + Comparação em Tempo Constante + Rate-Limit** | Nunca armazena senha em texto puro no código ou no `.exe`; inviabiliza força bruta offline (*key stretching*), elimina *timing side-channels* (XOR constante), aplica cooldown progressivo após 3 erros e não expõe flag `--dev` sem senha. |
| **Persistência Restrita à Sessão** | **Estado em memória (`std::atomic<bool>`) sem persistência em `.ini`** | Garante que o aplicativo sempre inicie limpo no modo usuário final, impedindo adulteração de arquivos de configuração e evitando esquecer o console ativo na máquina de um cliente. |
| **Log Unificado & Replay Inicial** | **`logs/session.log` em modo append (`"a"`) sem buffer (`_IONBF`) + `FILE_APPEND_DATA`** | Captura saídas de C++ e de todos os subprocessos desde o startup sem sobrescrita concorrente nem *deadlock* de pipe. Ao ativar o Modo Desenvolvedor após o startup, os últimos 64 KB da sessão são reimpressos automaticamente no console. |
| **Proteção do Console Alocado** | **`AllocConsole()` + `DeleteMenu(SC_CLOSE)` + `SetConsoleCtrlHandler`** | Permite abrir/fechar o console ao vivo sem reiniciar a GUI. Desabilitar o botão `X` (console clássico) e ignorar `CTRL_C_EVENT`/`CTRL_BREAK_EVENT` impede que o desenvolvedor encerre acidentalmente o `gui_seletor.exe`. |
| **Execução Centralizada de Subprocessos** | **`PythonBridge::executarComandoRaw()` via `CreateProcessMsixSafeA` + `cmd.exe /d /s /c`** | Substitui as chamadas `std::system()` legadas. Preserva operadores de shell (`pushd`, `&&`, `>`, `\|`), compatibilidade MSIX (*Desktop App Policy*), usa `CREATE_NO_WINDOW` no modo normal e herda o console ao vivo no modo dev. |
| **Eliminação de `input()` Bloqueante** | **Polling automático de URL no `upload_youtube_core.pyx`** | Substitui o único `input()` do projeto (que lançaria `EOFError` com `stdin = NUL`) por monitoramento contínuo da URL do YouTube Studio, seguindo o mesmo padrão resiliente do `upload_tiktok_core.pyx`. |
| **Interface de Acesso na Barra Superior** | **Botão `⚙` em `CustomTitleBar` + `wxMenu` ancorado + `DevPasswordDialog`** | Mantém a linguagem visual do app (tema claro/escuro via `ThemeManager`), posicionando o menu de configurações ao lado do sino `🔔` com item único `"Modo Desenvolvedor"`, badge verde e sufixo `[DEV]` no título quando ativo. |

---

## 2. Diagrama de Fluxo Ponta a Ponta

```mermaid
flowchart TD
    subgraph STARTUP["1. Startup Silencioso, AppPaths & I/O Unicode (Makefile, AppPaths & DevModeManager)"]
        EXE["gui_seletor.exe (-mwindows / Windows GUI)\nNenhum console criado pelo SO"] --> APP["SeletorApp::OnInit()\n1. AppPaths::Initialize()\n2. DevModeManager::InitializeAppEnvironment()"]
        APP --> ENV["Define PYTHONUTF8=1 e\nPYTHONIOENCODING=utf-8:replace\n(_wputenv_s + SetEnvironmentVariableW)"]
        ENV --> PATH_RES{"AppPaths::DataDir()/logs\ngravavel?"}
        PATH_RES -->|"Sim"| LOG_PRIMARY["Usa DataDir()/logs/session.log"]
        PATH_RES -->|"Nao"| LOG_TEMP{"%TEMP%/Shorts Factory AI/logs\ngravavel?"}
        LOG_TEMP -->|"Sim"| LOG_FALLBACK["Usa fallback em TEMP"]
        LOG_TEMP -->|"Nao"| LOG_NUL["Fallback seguro: L'NUL'"]
        LOG_PRIMARY --> REDIR["_wfreopen_s (stdout/stderr -> 'a' + _IONBF, stdin -> 'NUL')"]
        LOG_FALLBACK --> REDIR
        LOG_NUL --> REDIR
    end

    subgraph AUTH["2. Menu Superior, Senha e Ciclo do Console (CustomTitleBar, gui_main & DevModeManager)"]
        UI["CustomTitleBar: [⚙] [🔔] [—] [□] [✕]"] --> CLICK["Clique em ⚙ -> PopupMenu\nItem: [ ] Modo Desenvolvedor"]
        CLICK --> CHECK_STATE{"DevModeManager::IsEnabled()?"}
        CHECK_STATE -->|"Nao (OFF)"| DLG["DevPasswordDialog (ThemeManager)\nCampo wxTE_PASSWORD"]
        DLG --> VERIFY{"VerifyPassword()\nSHA-256 x100k + Salt\n(Constant-Time + Cooldown)"}
        VERIFY -->|"Invalida"| ERR["Erro inline / Cooldown\n(2s -> 5s -> 10s apos 3 erros)"]
        VERIFY -->|"Valida"| ENABLE["DevModeManager::Enable()\n1. Snapshot logs/session.log (ate 64 KB)\n2. AllocConsole() + _wfreopen_s(CONOUT$/CONIN$) + UTF-8\n3. Desabilita X e ignora Ctrl+C/Break\n4. Imprime replay + banner AO VIVO"]
        ENABLE --> BADGE_ON["Badge verde em ⚙ + titulo [DEV]"]
        CHECK_STATE -->|"Sim (ON)"| CONFIRM["Confirmacao Sim/Nao"]
        CONFIRM -->|"Sim"| DISABLE["DevModeManager::Disable()\n1. _wfreopen_s -> session.log / NUL\n2. Remove CtrlHandler + FreeConsole()"]
        DISABLE --> BADGE_OFF["Apaga badge em ⚙ + restaura titulo"]
    end

    subgraph EXEC["3. Execucao Centralizada de Subprocessos (PythonBridge, BackgroundTagger & WinProcessHelper)"]
        CALLER["PythonBridge / AudioProcessor / BlockProcessor /\nContentEnhancer / TimelineBuilder / VideoCutter /\nVisualAssetManager"] --> RAW["PythonBridge::executarComandoRaw(cmd, forceSilent)\ncmd.exe /d /s /c -> CreateProcessMsixSafeA"]
        RAW --> MODE{"IsEnabled() && !forceSilent?"}
        MODE -->|"Nao (Usuario Final)"| HIDDEN["CREATE_NO_WINDOW\nCreateFileW: stdin=NUL | stdout/stderr=GetLogFilePathW()"]
        MODE -->|"Sim (Desenvolvedor)"| LIVE["creationFlags=0\nHerda console alocado (logs em tempo real)"]
        TAGGER["BackgroundTagger::runHiddenProcess()"] --> ALWAYS_SILENT["Sempre CREATE_NO_WINDOW\nCreateFileW -> GetLogFilePathW() (nao polui console dev)"]
    end

    REDIR --> UI
    BADGE_ON -. "g_devModeEnabled = true" .-> MODE
    BADGE_OFF -. "g_devModeEnabled = false" .-> MODE
```

---

## 3. Camada 1: Subsistema GUI, `AppPaths`, Ambiente UTF-8 e Log de Sessão

### 3.1. Migração para Subsistema GUI ([Makefile](../../Makefile#L9))
* A flag `-mwindows` foi adicionada em `LDFLAGS` ([L9](../../Makefile#L9)), configurando o cabeçalho PE de `dist/gui_seletor.exe` e `dist/GetMyHWID.exe` para `Subsystem 00000002 (Windows GUI)` em vez de `00000003 (Windows CUI)`.
* `DevModeManager.cpp` foi incorporado a `SRCS` ([L64](../../Makefile#L64)) e `logs/` foi adicionado ao [.gitignore](../../.gitignore#L7).
* Os protótipos legados `PythonBridgeSemconsole.cpp` e `MakefileSemConsole` foram removidos para manter uma única fonte de verdade.

### 3.2. Inicialização do Ambiente, Resolução via `AppPaths` e APIs Wide ([DevModeManager.cpp](../../DevModeManager.cpp#L92-L188))
Executado logo após `AppPaths::Initialize()` no início de `SeletorApp::OnInit()` ([gui_main.cpp:L267-L270](../../gui_main.cpp#L267-L270)), antes de qualquer *thread* ou subprocesso:
1. **Variáveis Python UTF-8:** no Windows, define `PYTHONUTF8=1` e `PYTHONIOENCODING=utf-8:replace` simultaneamente via `_wputenv_s` e `SetEnvironmentVariableW` ([L159-L163](../../DevModeManager.cpp#L159-L163)), seguindo o mesmo padrão defensivo de [AppPaths.cpp](../../AppPaths.cpp#L111-L114).
2. **Resolução Segura do Log (`TryInitializeLogInDir`, [L92-L121](../../DevModeManager.cpp#L92-L121)):**
   * Usa `AppPaths::DataDir() / "logs"` como diretório primário (ou `overrideBaseDir / "logs"` em testes unitários), evitando dependência frágil de `fs::current_path()`.
   * Caso o diretório primário não seja gravável (ex.: atalho iniciado em `Program Files`), faz *fallback* automático para `fs::temp_directory_path() / "Shorts Factory AI" / "logs"` e, em último caso, deixa `g_logFilePath` vazio para redirecionamento seguro a `L"NUL"`.
   * Armazena o caminho internamente como `std::filesystem::path` e expõe `GetLogFilePathFs()`, `GetLogFilePathW()` e `GetLogFilePath()` protegidos por `g_consoleMutex` ([L296-L315](../../DevModeManager.cpp#L296-L315)).
3. **Streams CRT Sem Buffer via Wide API:** `RedirectCrtStreamsToLogLocked()` ([L132-L152](../../DevModeManager.cpp#L132-L152)) reconecta `stdout`/`stderr` usando `_wfreopen_s` com `g_logFilePath.wstring()` em modo append (`L"a"`) e `setvbuf(..., _IONBF, 0)` (fallback para `L"NUL"`), garantindo suporte completo a nomes de usuário Windows com acentos e espaços.

---

## 4. Camada 2: Autenticação Criptográfica e Ciclo de Vida do Console (`DevModeManager` & `sha256.h`)

### 4.1. Compartilhamento de `SHA256` sem Violação de ODR ([sha256.h](../../sha256.h#L24-L152))
* Como [HWIDManager.cpp](../../HWIDManager.cpp#L2) já incluía `sha256.h`, todas as definições fora da classe (`transform`, `init`, `update`, `final`, `K[64]` e `SHA224_256_BLOCK_SIZE`) receberam o qualificador `inline` (C++17), eliminando erros de linkagem (`multiple definition`) sem dependências externas.

### 4.2. Validação de Senha e Proteção Anti-Brute-Force ([DevModeManager.cpp](../../DevModeManager.cpp#L198-L225))
* **Derivação (`ComputeStretchedHashHex`, [L39-L56](../../DevModeManager.cpp#L39-L56)):** concatena `SeletorTikTok::DevMode::v1:<senha>` e executa **100.000 iterações** de SHA-256 sobre os 32 bytes do digest.
* **Comparação Segura (`ConstantTimeEquals`, [L58-L65](../../DevModeManager.cpp#L58-L65)):** compara os hashes por acumulação bitwise (`diff |= a[i] ^ b[i]`) sem *early return*.
* **Rate-Limit em Memória:** após 3 erros consecutivos, aplica bloqueio temporário progressivo (`2s` ➔ `5s` ➔ `10s`) e zera o contador ao autenticar com sucesso.

### 4.3. Ativação e Desativação Dinâmica sem Reiniciar ([DevModeManager.cpp](../../DevModeManager.cpp#L227-L294))
* **`Enable()` ([L227-L277](../../DevModeManager.cpp#L227-L277)):**
  1. Dá `fflush` e lê os últimos 64 KB de `logs/session.log` em memória (`ReadTailSnapshot`, [L67-L90](../../DevModeManager.cpp#L67-L90), também exposto via `ReadLogTailSnapshot()` para testes).
  2. Aloca o console via `AllocConsole()`, redireciona `L"CONOUT$"`/`L"CONIN$"` via `_wfreopen_s` com `_IONBF` e ativa `CP_UTF8` em entrada/saída.
  3. Remove `SC_CLOSE` do menu de sistema da janela do console (`DeleteMenu`) e registra `DevConsoleCtrlHandler` ([L124-L130](../../DevModeManager.cpp#L124-L130)) ignorando `CTRL_C_EVENT` e `CTRL_BREAK_EVENT`.
  4. Imprime o *replay* dos logs anteriores da sessão seguido pelo banner `MODO DESENVOLVEDOR ATIVADO (AO VIVO)` e ativa `g_devModeEnabled`.
* **`Disable()` / `Shutdown()` ([L279-L294](../../DevModeManager.cpp#L279-L294)):**
  1. Desativa `g_devModeEnabled` atomicamente.
  2. Reconecta `stdout`/`stderr`/`stdin` para `logs/session.log` / `L"NUL"` **antes** de remover o `CtrlHandler` e chamar `FreeConsole()`, evitando escrita em *handles* desconectados.

---

## 5. Camada 3: Execução Centralizada de Subprocessos e Blindagem Python

### 5.1. `PythonBridge::executarComandoRaw()` ([PythonBridge.cpp](../../PythonBridge.cpp#L38-L104))
* Invoca `COMSPEC` (`cmd.exe /d /s /c "<cmd>"`) via [CreateProcessMsixSafeA](../../WinProcessHelper.h#L21-L94), garantindo compatibilidade tanto no executável desktop quanto em pacotes **MSIX / Microsoft Store** (`PROC_THREAD_ATTRIBUTE_DESKTOP_APP_POLICY`):
  * `/d` ignora scripts *AutoRun* do registro do Windows.
  * `/s /c` remove exatamente o par mais externo de aspas, preservando espaços em caminhos, aspas aninhadas e operadores de shell (`pushd`, `&&`, `>`, `|`, `popd`).
* **Modo Normal (`!DevModeManager::IsEnabled() || forceSilent`):**
  * Usa `CREATE_NO_WINDOW` (que cria uma sessão de console sem janela herdada por processos netos como `python.exe -> ffmpeg.exe`, evitando o problema do `DETACHED_PROCESS`).
  * Abre *handles* herdáveis explícitos com `CreateFileW`: `hNulIn` (`L"NUL"`, leitura) e `hLogOut` (`DevModeManager::GetLogFilePathW()` com `FILE_APPEND_DATA | FILE_SHARE_READ | FILE_SHARE_WRITE`, fallback `L"NUL"`). Fecha as cópias locais dos *handles* imediatamente após `CreateProcessMsixSafeA` para evitar vazamento.
* **Modo Desenvolvedor (`DevModeManager::IsEnabled() && !forceSilent`):**
  * Usa `creationFlags = 0` e herança direta do console alocado, transmitindo toda a saída ao vivo no terminal.

### 5.2. Eliminação de `system()` Soltos e Comportamento do `BackgroundTagger`
* Todas as chamadas diretas a `system()` nos fluxos de processamento foram migradas para `PythonBridge::executarComandoRaw()` em [AudioProcessor.cpp](../../AudioProcessor.cpp), [BlockProcessor.cpp](../../BlockProcessor.cpp), [ContentEnhancer.cpp](../../ContentEnhancer.cpp), [TimelineBuilder.cpp](../../TimelineBuilder.cpp), [VideoCutter.cpp](../../VideoCutter.cpp) e [VisualAssetManager.cpp](../../VisualAssetManager.cpp) (removendo o `cmd /c` redundante).
* [BackgroundTagger.cpp](../../BackgroundTagger.cpp#L165-L203) utiliza `CreateProcessMsixSafeA`, `STARTF_USESTDHANDLES` e `CreateFileW` apontando para `L"NUL"` / `DevModeManager::GetLogFilePathW()`. **Por decisão de design**, o `BackgroundTagger` permanece sempre silencioso (`CREATE_NO_WINDOW`, gravando apenas em `logs/session.log`) mesmo com o Modo Desenvolvedor ativo, para evitar que a indexação contínua em segundo plano polua o console ao vivo durante depurações.

### 5.3. Remoção do `input()` Bloqueante ([upload_youtube_core.pyx](../../upload_youtube_core.pyx#L102-L115))
* O `input()` que aguardava ENTER no console durante o primeiro login no YouTube Studio foi substituído por um loop de polling a cada 2 segundos sobre `driver.current_url` (alinhado ao [upload_tiktok_core.pyx](../../upload_tiktok_core.pyx#L202-L215)), recompilado em `upload_youtube_core.pyd`.

---

## 6. Camada 4: Interface na Barra Superior e Diálogo de Senha (`CustomTitleBar` & `gui_main.cpp`)

* **Botão `⚙` ao lado do sino ([CustomTitleBar.cpp](../../CustomTitleBar.cpp#L123-L132)):** inserido imediatamente à esquerda de `m_btnNotification` (`[⚙] [🔔] [—] [□] [✕]`). `SetDevModeActive(bool)` ([L253-L261](../../CustomTitleBar.cpp#L253-L261)) acende uma badge verde (`RGB(46, 204, 113)`) e atualiza o *tooltip* quando ativo.
* **Menu Popup Ancorado (`ShowSettingsMenu`, [gui_main.cpp:L3043-L3059](../../gui_main.cpp#L3043-L3059)):** contém exclusivamente o item marcável `"Modo Desenvolvedor"`, posicionado exatamente abaixo do botão `⚙` via `ClientToScreen` ➔ `ScreenToClient`.
* **Diálogo Modal Estilizado (`DevPasswordDialog`, [gui_main.cpp:L191-L262](../../gui_main.cpp#L191-L262)):** segue o tema claro/escuro do `ThemeManager`, utiliza `wxTE_PASSWORD | wxTE_PROCESS_ENTER`, exibe feedback inline em vermelho e aciona `DevModeManager::Enable()` ao validar. Ao fechar o aplicativo, `OnCloseWindow()` ([L3121](../../gui_main.cpp#L3121)) executa `DevModeManager::Shutdown()`.

---

## 7. Matriz de Estados e Cenários de Falha (Resiliência)

| Cenário / Evento | Comportamento do Sistema | Proteção Aplicada |
| :--- | :--- | :--- |
| **Startup normal (usuário final)** | Nenhum terminal abre ou pisca; tarefas iniciais gravam em `logs/session.log` | `-mwindows` + `CREATE_NO_WINDOW` + `PYTHONUTF8=1` |
| **Usuário Windows com acento/espaço ou atalho em `Program Files`** | Log criado corretamente no `DataDir` ou em `%TEMP%\Shorts Factory AI\logs` | `AppPaths::DataDir()` + `CreateFileW` + `_wfreopen_s` + fallback `TEMP` |
| **Script Python imprime emojis/acentos sem console** | Escrita concluída em UTF-8 sem crash | `PYTHONUTF8=1` + `PYTHONIOENCODING=utf-8:replace` |
| **Diretórios primário e `TEMP` sem permissão de escrita** | Fallback automático para dispositivo `L"NUL"` | Nunca passa `hStdOutput = NULL` (evita `Bad file descriptor`) |
| **3+ tentativas incorretas de senha** | Mensagem inline informando tempo restante | Cooldown progressivo (`2s` ➔ `5s` ➔ `10s`) |
| **Ativação após o app já estar aberto** | Console abre imediatamente sem reiniciar e exibe logs anteriores | *Replay* dos últimos 64 KB de `logs/session.log` |
| **Usuário tenta clicar no `X` ou apertar `Ctrl+C` no console dev** | Interface gráfica permanece intacta no console clássico | `DeleteMenu(SC_CLOSE)` + `SetConsoleCtrlHandler` |
| **Desativação com subprocesso em andamento** | Novos subprocessos voltam a ser ocultos e `stdout`/`stderr` retornam ao log | `RedirectCrtStreamsToLogLocked()` antes de `FreeConsole()` |
| **Primeiro login no YouTube Studio sem console** | Aguarda login no Chrome automaticamente e retoma upload | Polling de `driver.current_url` em `upload_youtube_core.pyx` |

---

## 8. Limitações Conhecidas e Ressalvas Operacionais

1. **Windows Terminal (`wt.exe`) no Windows 11:**
   * Quando o Windows 11 hospeda o console alocado pelo `AllocConsole()` dentro do Windows Terminal (`wt.exe`), a remoção do item `SC_CLOSE` via `DeleteMenu(GetSystemMenu(GetConsoleWindow(), FALSE), SC_CLOSE, ...)` pode não impedir o fechamento da aba/janela pelo usuário.
   * Nesse caso, o sistema operacional envia `CTRL_CLOSE_EVENT`, que não é interceptado por `DevConsoleCtrlHandler` (que trata apenas `CTRL_C_EVENT` e `CTRL_BREAK_EVENT`), podendo encerrar o processo hospedeiro (`gui_seletor.exe`). Portanto, o desenvolvedor deve sempre fechar o console usando o item `"Modo Desenvolvedor"` no menu `⚙`.
2. **Saída ao vivo não é espelhada em disco (sem *tee*):**
   * Enquanto o Modo Desenvolvedor está ativo, `stdout`/`stderr` e subprocessos escrevem diretamente no `CONOUT$` / console herdado. Eventos ocorridos durante a janela ao vivo não entram no `logs/session.log` para um eventual segundo replay na mesma execução.
3. **Rotação obrigatória da senha padrão antes de releases públicos:**
   * O código-fonte em [DevModeManager.cpp](../../DevModeManager.cpp#L26-L28) mantém um hash temporário de desenvolvimento (`DEV_MODE_PASSWORD_HASH`) para facilitar testes locais. Antes de gerar builds públicos ou publicar na Microsoft Store, gere um hash dedicado e substitua a macro (ou injete `-DDEV_MODE_PASSWORD_HASH=...` no pipeline de build).

### Procedimento Operacional: Rotação da Senha
1. Execute localmente (nunca envie a senha em texto puro para o Git):
   ```powershell
   python tools/gerar_hash_dev.py
   ```
2. Copie o hash hexadecimal de 64 caracteres gerado e substitua o valor de `DEV_MODE_PASSWORD_HASH` em [DevModeManager.cpp](../../DevModeManager.cpp#L28) (ou passe via flag de compilação `-DDEV_MODE_PASSWORD_HASH`).
3. Recompile o executável (`make -j$(nproc)` ou `build_release.bat`).

---

## 9. Mapeamento dos Arquivos da Arquitetura

* **[AppPaths.h](../../AppPaths.h) & [AppPaths.cpp](../../AppPaths.cpp):** Resolução de `BinDir()` / `DataDir()` (portátil vs. MSIX `%LOCALAPPDATA%`) e diretórios graváveis de cache/logs.
* **[DevModeManager.h](../../DevModeManager.h) & [DevModeManager.cpp](../../DevModeManager.cpp):** Inicialização UTF-8/log (`AppPaths::DataDir()` + fallback `TEMP`/`NUL`), validação SHA-256 x100k em tempo constante com cooldown, `AllocConsole()`/`FreeConsole()` via `_wfreopen_s`, *replay* de log e proteção contra `X`/`Ctrl+C`.
* **[sha256.h](../../sha256.h):** Implementação SHA-256 *header-only* com funções/constantes `inline` (C++17) compartilhada entre `HWIDManager` e `DevModeManager`.
* **[tools/gerar_hash_dev.py](../../tools/gerar_hash_dev.py):** Utilitário CLI para gerar e testar (`--self-test`) o hash da senha do Modo Desenvolvedor.
* **[WinProcessHelper.h](../../WinProcessHelper.h):** Wrapper `CreateProcessMsixSafeA` para criação segura de processos com identidade MSIX (`PROC_THREAD_ATTRIBUTE_DESKTOP_APP_POLICY`).
* **[PythonBridge.h](../../PythonBridge.h) & [PythonBridge.cpp](../../PythonBridge.cpp):** Motor central `executarComandoRaw()` via `CreateProcessMsixSafeA` + `cmd.exe /d /s /c` com `CreateFileW` e alternância dinâmica entre `CREATE_NO_WINDOW` e console ao vivo.
* **[AudioProcessor.cpp](../../AudioProcessor.cpp), [BlockProcessor.cpp](../../BlockProcessor.cpp), [ContentEnhancer.cpp](../../ContentEnhancer.cpp), [TimelineBuilder.cpp](../../TimelineBuilder.cpp), [VideoCutter.cpp](../../VideoCutter.cpp), [VisualAssetManager.cpp](../../VisualAssetManager.cpp) & [BackgroundTagger.cpp](../../BackgroundTagger.cpp):** Migração de `system()` para `PythonBridge::executarComandoRaw()` e blindagem de *handles* (`CreateFileW` + `GetLogFilePathW()`) do indexador em segundo plano.
* **[upload_youtube_core.pyx](../../upload_youtube_core.pyx):** Substituição do `input()` bloqueante por polling automático de login no YouTube Studio.
* **[CustomTitleBar.h](../../CustomTitleBar.h), [CustomTitleBar.cpp](../../CustomTitleBar.cpp) & [gui_main.cpp](../../gui_main.cpp):** Botão `⚙` na barra superior, menu popup `"Modo Desenvolvedor"`, diálogo modal `DevPasswordDialog` e integração de startup/encerramento.
* **[Makefile](../../Makefile) & [.gitignore](../../.gitignore):** Linkagem com `-mwindows`, inclusão de `DevModeManager.cpp` e exclusão de `logs/` do versionamento.
* **[tests/test_dev_mode_manager.cpp](../../tests/test_dev_mode_manager.cpp) & [tests/test_dev_mode_docs_and_win32.py](../../tests/test_dev_mode_docs_and_win32.py):** Suíte de testes unitários C++17 (resolução de paths, Unicode, fallback somente leitura, replay 64 KB, cooldown e ciclo de vida) e validação estática/documental em Python.
