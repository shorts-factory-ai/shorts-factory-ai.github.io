# 📦 Arquitetura Técnica: Dual-Build Isolado (Site `.exe` + Microsoft Store `.msix`)

Este documento descreve em profundidade a arquitetura de **compilação, empacotamento e execução dual-build** do **Shorts Factory AI / Seletor de Conteúdo**, permitindo manter intacto o instalador tradicional fora da loja (`Instalador_Seletor_Setup.exe` via Inno Setup) enquanto gera, a partir da mesma base de código, um pacote nativo **MSIX** (`ShortsFactoryAI_vX.Y.Z.msix`) compatível com a sandbox `WindowsApps` e em conformidade com as políticas da Microsoft Store (**10.2.2**, **10.5** e **10.8.1**).

---

## 1. Visão Geral & Matriz Comparativa `.exe` vs `.msix`

| Dimensão | Build Tradicional (Site / `.exe`) | Build Microsoft Store (`.msix` / `-DMICROSOFT_STORE_BUILD`) | Referência |
| :--- | :--- | :--- | :--- |
| **Target no `Makefile`** | `make` → objetos em `build/` (`*.o`) + `seletor_rc.o` | `make clean_store && make store` → objetos em `build_store/*.o` + `build_store/seletor_rc.o` | [Makefile](../../Makefile) |
| **Executável Principal** | `dist/gui_seletor.exe` (+ `dist/GetMyHWID.exe`) | `dist_store/gui_seletor.exe` (`GetMyHWID.exe` excluído) | [build_msix.ps1](../../packaging/msix/build_msix.ps1) |
| **`BinDir()` (Leitura)** | Pasta de instalação do `.exe` | Pasta imutável do pacote MSIX (`WindowsApps`) — estritamente somente leitura | [AppPaths.cpp](../../AppPaths.cpp) |
| **`DataDir()` (Gravação)** | Igual a `BinDir()` (modo portátil) | `%LOCALAPPDATA%\Shorts Factory AI\Data` (fallback: `%TEMP%\Shorts Factory AI\Data`) | [AppPaths.cpp](../../AppPaths.cpp) |
| **Auto-Updater (`VersionChecker` / `UpdateDialog`)** | Ativo em runtime e no badge da janela | Excluído da compilação (`STORE_SRCS`) e isolado via `#ifndef MICROSOFT_STORE_BUILD` | [Makefile](../../Makefile), [gui_main.cpp](../../gui_main.cpp) |
| **Atualização `yt-dlp -U`** | Ativa em caso de falha de download | Bloqueada em compile-time (`#ifndef MICROSOFT_STORE_BUILD`) e runtime (`!AppPaths::IsStorePackage()`) | [ContentEnhancer.cpp](../../ContentEnhancer.cpp) |
| **Instalação runtime via `pip`** | Permitida via `runtime_deps.py` (`python_embed`) | Removida de [PythonBridge.cpp](../../PythonBridge.cpp) (`#ifdef MICROSOFT_STORE_BUILD`) e bloqueada por [runtime_deps_store.py](../../packaging/msix/runtime_deps_store.py) | [PythonBridge.cpp](../../PythonBridge.cpp), [runtime_deps_store.py](../../packaging/msix/runtime_deps_store.py) |
| **Autoposter via Navegador (Opção A)** | `undetected_chromedriver` ativo com download/patch automático | `SE_OFFLINE=true`; usa apenas `chromedriver.exe` local (`BinDir` ou `DataDir/drivers/`) ou informa que o recurso é exclusivo da versão `.exe` | [PanelExtras.cpp](../../PanelExtras.cpp), [upload_youtube_core.pyx](../../upload_youtube_core.pyx), [upload_tiktok_core.pyx](../../upload_tiktok_core.pyx) |
| **Título da Janela Principal** | Título padrão do Seletor | `"Shorts Factory AI"` (alinhado à identidade da Store) | [gui_main.cpp](../../gui_main.cpp) |
| **Identidade e Distribuição** | Instalador Inno Setup + auto-updater GitHub | `AppxManifest.xml` (`StoreAssets\`, `MaxVersionTested="10.0.26100.0"`) + assinatura gratuita Partner Center | [AppxManifest.xml](../../packaging/msix/AppxManifest.xml) |

---

## 2. Diagrama de Fluxo Dual-Build

```mermaid
flowchart TD
    SRC["Codigo-fonte unico (C++17 + Python/Cython)\nAppPaths + WinProcessHelper (UTF-8 -> UTF-16)"] --> BUILD_EXE["make (.exe Site)\nbuild/*.o -> dist/gui_seletor.exe\nDataDir == BinDir | Auto-Updater ON"]
    SRC --> BUILD_STORE["make clean_store && make store (-DMICROSOFT_STORE_BUILD)\nbuild_store/*.o -> dist_store/gui_seletor.exe\nVersionChecker/UpdateDialog excluidos de STORE_SRCS"]

    BUILD_EXE --> SITE_PACK["build_release.bat + Inno Setup\nInclui ffprobe.exe | Remove vm_compiler.py e *.cp311-*.pyd\nInstalador_Seletor_Setup.exe"]
    BUILD_STORE --> MSIX_STAGE["packaging/msix/build_msix.ps1\nStoreAssets\\ | runtime_deps_store.py | Gate pip/updater\nShortsFactoryAI_vX.Y.Z.msix"]

    MSIX_STAGE --> STORE_RUNTIME["Sandbox WindowsApps (MSIX Runtime)\nDataDir = %LOCALAPPDATA%\\Shorts Factory AI\\Data\nSE_OFFLINE=true | Politicas 10.2.2 / 10.5 / 10.8.1"]
```

---

## 3. Arquitetura de Caminhos, Isolamento Read-Only vs Writable e UTF-8

No Windows MSIX, o diretório onde `gui_seletor.exe` reside (`WindowsApps`) é **estritamente somente leitura**, enquanto qualquer gravação em caminhos relativos ao CWD inicial ou na pasta de instalação falha com `ERROR_ACCESS_DENIED`. Toda a resolução de caminhos foi centralizada em [AppPaths.h](../../AppPaths.h) e [AppPaths.cpp](../../AppPaths.cpp).

### 3.1 Fluxo de Inicialização (`AppPaths::Initialize()`)

1. **`BinDir()`:** resolvido via `GetModuleFileNameW` (UTF-16 → `fs::path`). Contém binários imutáveis (`gui_seletor.exe`, `ffmpeg.exe`, `ffprobe.exe`, `yt-dlp.exe`, `deno.exe`, `cacert.pem`, scripts `.py`, `.pyd`, `python_embed/`, `assets/`, `sfx/`, `sfx_transitions/`).
2. **`HasPackageIdentity()` & `IsStorePackage()`:**
   - Em compilação Store (`#ifdef MICROSOFT_STORE_BUILD`), `IsStorePackage()` retorna `true` incondicionalmente.
   - Sem a macro, `DetectPackageIdentity()` consulta `GetCurrentPackageFullName` em `kernel32.dll`; se houver identidade MSIX em runtime, também ativa o comportamento Store.
3. **`DataDir()` gravável:**
   - **Store (`g_isStorePackage == true`):** resolve `%LOCALAPPDATA%\Shorts Factory AI\Data` (usando `GetEnvironmentVariableW(L"LOCALAPPDATA", ...)`). Cria a pasta e ajusta o CWD para `g_dataDir`. Se houver erro de permissão/acesso, faz fallback explícito para `fs::temp_directory_path() / L"Shorts Factory AI" / L"Data"`.
   - **`.exe` fora da Store (`g_isStorePackage == false`):** `g_dataDir = g_binDir`, preservando integralmente a portabilidade do aplicativo.
4. **Seeding inicial (`SeedFileIfMissing` / `SeedDirRecursiveIfMissing`):** no modo Store, copia sem sobrescrever de `BinDir` para `DataDir`: `templates.ini`, `banco_tags.txt`, `musica/` e `database/`.
5. **Prepend no `PATH` e variáveis propagadas para Python/Cython (Win32):**
   - Sempre define: `SELETOR_BIN_DIR`, `SELETOR_DATA_DIR`, `SELETOR_MODELS_DIR` (`<DataDir>/models_cache`), `NUMBA_CACHE_DIR` (`<DataDir>/cache/numba`), e injeta `g_binDir` no início do `PATH`.
   - No modo Store (`g_isStorePackage == true`), define também `SELETOR_STORE_BUILD=1`, `PYTHONDONTWRITEBYTECODE=1`, `TMP`/`TEMP`, `TORCH_HOME`, `HF_HOME`, `XDG_CACHE_HOME` e `U2NET_HOME` dentro de `<DataDir>/cache/`.
   - No `.exe`, valida se `TEMP`/`TMP` são realmente graváveis via `IsDirectoryWritable` e aplica fallback para `<DataDir>/cache/tmp` se necessário.

### 3.2 API Pública de `AppPaths`

- `AppPaths::BinFile(rel)` / `AppPaths::BinFileUtf8(relUtf8)` — acesso a executáveis, scripts e `cacert.pem` em `BinDir`.
- `AppPaths::DataFile(rel)` / `AppPaths::DataFileUtf8(relUtf8)` — leitura e gravação de configurações, bancos, logs, caches e saídas padrão em `DataDir`.
- `AppPaths::ResolveAsset(rel)` / `AppPaths::ResolveAssetUtf8(relUtf8)` — procura primeiro em `DataDir / rel` (assets baixados/sincronizados pelo usuário) e faz fallback para `BinDir / rel` (assets empacotados).
- `AppPaths::FindToolCommand(exeName, fallbackCmd)` — procura o binário via `BinFile` / `DataFile` com caminho UTF-8 entre aspas (`"..."`), preservando funcionamento quando `DataDir != BinDir` ou há espaços/acentos no caminho.

### 3.3 Padrão Obrigatório UTF-8 (Contas com Acentos no Windows)

No MSVC/MinGW no Windows, `std::filesystem::path(std::string)` interpreta strings usando a codepage ANSI (`CP_ACP`), corrompendo pastas de usuários com acentos como `C:\Users\João\...`. Toda a base C++ foi padronizada para:
- Converter `std::string` UTF-8 para `std::filesystem::path` usando **`fs::u8path(...)`**.
- Converter `std::filesystem::path` para `std::string` usando **`.u8string()`** (em vez de `.string()`).
- Converter `wxString` para UTF-8 usando **`std::string(wxStr.ToUTF8())`** (em vez de `.ToStdString()`), e reconstruir `wxString` com **`wxString::FromUTF8(...)`**.

---

## 4. Subprocessos MSIX-Safe e Unicode (`WinProcessHelper.h`)

Chamadas a `CreateProcessA` ou `wxExecute` com strings concatenadas quebram em caminhos Unicode e podem perder a herança correta da Desktop Bridge em pacotes MSIX. [WinProcessHelper.h](../../WinProcessHelper.h) fornece quatro primitivas Wide (UTF-16):

- `Utf8ToWideWin32(utf8)`: conversão via `MultiByteToWideChar(CP_UTF8, ...)`.
- `CreateProcessMsixSafeW(...)`: configura `STARTUPINFOEXW` com `PROC_THREAD_ATTRIBUTE_DESKTOP_APP_POLICY` (`PROCESS_CREATION_DESKTOP_APP_BREAKAWAY_ENABLE_PROCESS_TREE` | `...OVERRIDE`) quando `AppPaths::HasPackageIdentity()` for `true`, chamando `CreateProcessW`.
- `LaunchAsyncProcessMsixSafeUtf8(...)`: inicia processo assíncrono Unicode retornando `PROCESS_INFORMATION` real (permitindo `WaitForSingleObject` / cancelamento seguro em `TerminateProcess`).
- `RunSyncCommandMsixSafeUtf8(...)`: executa comandos síncronos via `GetEnvironmentVariableW(L"COMSPEC", ...)` + `CreateProcessW` sem abrir janela de console.

**Principais pontos de integração no C++:**
- [PythonBridge.cpp](../../PythonBridge.cpp): `executarScript` resolve `AppPaths::BinFile(fs::u8path(scriptName))` **antes** do CWD (impedindo sombreamento por arquivos no diretório de dados), `detectPythonCommand()` retorna `.u8string()`, e `RunCommandWin32OrPosix` executa via `CreateProcessMsixSafeW`.
- [BackgroundTagger.cpp](../../BackgroundTagger.cpp): `detectPython()` em UTF-8 e execução oculta via `CreateProcessMsixSafeW`.
- [TitulosDialog.h](../../TitulosDialog.h): `RunCancelableScript` substituído no Windows por `LaunchAsyncProcessMsixSafeUtf8` com sinalização graciosa + timeout antes de `TerminateProcess`.
- [gui_main.cpp](../../gui_main.cpp): `OnOpenFolder` migrado para `ShellExecuteW(nullptr, L"open", ...)`; `OnPreviewIntro`, `OnPreviewSubtitle` e `OnPreviewWatermark` migrados para `RunSyncCommandMsixSafeUtf8`.

---

## 5. Conformidade com Políticas da Microsoft Store

### 5.1 Política 10.2.2 (Auto-Updates e Downloads Executáveis em Runtime)

| Mecanismo Bloqueado na Store | Implementação Store (`.msix`) | Comportamento Fora da Store (`.exe`) | Arquivos |
| :--- | :--- | :--- | :--- |
| **Auto-Updater do App** | `VersionChecker.cpp` e `UpdateDialog.cpp` removidos de `STORE_SRCS`; chamadas em `gui_main.cpp` isoladas via `#ifndef MICROSOFT_STORE_BUILD` | Checagem automática de release e atualização silenciosa mantidas | [Makefile](../../Makefile), [gui_main.cpp](../../gui_main.cpp) |
| **Auto-instalação Python (`pip`)** | `#ifdef MICROSOFT_STORE_BUILD` em `PythonBridge::verificarDependencias()` exclui URLs/comandos `pip install` do binário objeto + trava em runtime com `AppPaths::IsStorePackage()`; [build_msix.ps1](../../packaging/msix/build_msix.ps1) injeta [runtime_deps_store.py](../../packaging/msix/runtime_deps_store.py) | `pip install` automático de dependências faltantes preservado via `runtime_deps.py` | [PythonBridge.cpp](../../PythonBridge.cpp), [runtime_deps_store.py](../../packaging/msix/runtime_deps_store.py) |
| **Auto-update `yt-dlp -U`** | Bloco `yt-dlp -U` e retry desabilitados por `#ifndef MICROSOFT_STORE_BUILD` e `!AppPaths::IsStorePackage()` | Mantido ativo | [ContentEnhancer.cpp](../../ContentEnhancer.cpp) |
| **Autoposter Browser (Opção A)** | `SE_OFFLINE=true`; verifica se existe `chromedriver.exe` local em `BinDir` ou `DataDir/drivers/`. Se não houver, `PanelExtras.cpp` exibe mensagem explicando que o recurso é exclusivo da versão `.exe`, e `upload_*_core.pyx` lançam `RuntimeError` orientando o usuário | Mantido 100% com `undetected_chromedriver` (`uc.Chrome`) | [PanelExtras.cpp](../../PanelExtras.cpp), [upload_youtube_core.pyx](../../upload_youtube_core.pyx), [upload_tiktok_core.pyx](../../upload_tiktok_core.pyx) |
| **Sync de Assets do Drive** | `sync_assets_core.pyx` valida nomes com `os.path.realpath`/`os.path.commonpath` (anti path-traversal) e bloqueia extensões executáveis (`.exe`, `.dll`, `.bat`, `.cmd`, `.ps1`, `.py`, `.pyd`, `.msi`, `.vbs`, `.scr`) | Mesma proteção de segurança aplicada em ambos os builds | [sync_assets_core.pyx](../../sync_assets_core.pyx) |

### 5.2 Política 10.8.1 (Licenciamento Externo & Resiliência em VMs Hyper-V/Azure)

- **[HWIDManager.cpp](../../HWIDManager.cpp):**
  - Corrigido `#if defined(__WXMSW__) || defined(_WIN32)`.
  - Corrigido double-free de `BSTR` copiando com `_bstr_t bstr(vtProp.bstrVal, true)` antes de `VariantClear(&vtProp)`.
  - Adicionado `ReadMachineGuidFallback()`: se todas as consultas WMI retornarem vazias (cenário comum em VMs da certificação), lê `HKLM\SOFTWARE\Microsoft\Cryptography\MachineGuid` (somente leitura) + `GetComputerNameW` antes de retornar `"FAILURE"`.
- **[ValidationDialog.h](../../ValidationDialog.h) / [ValidationDialog.cpp](../../ValidationDialog.cpp):**
  - Removido `EndModal(wxID_CANCEL)` ilegal de dentro do construtor; agora armazena `bool m_hwidFailed = false` e encerra via `CallAfter` em `OnInitDialog()`.
  - Migrado `"license.dat"` e gravação da saída da VM para `AppPaths::DataFile(...)`.
  - Configurado `CURL_CA_BUNDLE` com `_wputenv_s` + `SetEnvironmentVariableW` usando `AppPaths::BinFile("cacert.pem")`, além de preferir `wxWebSession::New(wxWebSessionBackendWinHTTP)` no Windows.

### 5.3 Política 10.5 (Privacidade)

- Manifesto declara apenas `internetClient` e `rescap:Capability Name="runFullTrust"`.
- URL pública bilíngue configurada no Partner Center: `https://shorts-factory-ai.github.io/privacidade.html`.

---

## 6. Endurecimento dos Módulos Python / Cython

Além dos 11 módulos iniciais de escrita em cache/IA, toda a camada Python/Cython foi auditada e corrigida para respeitar `SELETOR_BIN_DIR`, `SELETOR_DATA_DIR`, Windows 11 24H2+ (sem `wmic.exe`) e Política 10.2.2:

| Grupo | Módulos | Correções Aplicadas |
| :--- | :--- | :--- |
| **IA, Embeddings & Imagens** | [siglip2_engine_core.pyx](../../siglip2_engine_core.pyx), [gerar_imagens_core.pyx](../../gerar_imagens_core.pyx), [gerar_parallax_core.pyx](../../gerar_parallax_core.pyx), [gerar_thumbnail_core.pyx](../../gerar_thumbnail_core.pyx) | Separação explícita entre `BIN_MODELS_CACHE_DIR` (leitura) e `writable_onnx_dir` (`SELETOR_MODELS_DIR` / `SELETOR_DATA_DIR`) nos downloads Nível 2/3; `gemini_files_cast_cache.json` movido para pasta gravável. |
| **RAG, Títulos & Roteiro** | [rag_titles_engine_core.pyx](../../rag_titles_engine_core.pyx), [rag_profiles_core.pyx](../../rag_profiles_core.pyx), [sync_rag_channels_core.pyx](../../sync_rag_channels_core.pyx), [indexar_titulos_core.pyx](../../indexar_titulos_core.pyx), [gerar_roteiro_core.pyx](../../gerar_roteiro_core.pyx) | Dados RAG gravados sob `SELETOR_DATA_DIR`; `epidemic_voices_cache.json` e `ffmpeg.exe` resolvidos por `SELETOR_DATA_DIR` / `SELETOR_BIN_DIR` + prepend no `PATH`. |
| **Áudio, Vídeo, Visão & Cortes** | [diretor_windows_cpu_core.pyx](../../diretor_windows_cpu_core.pyx), [montador_windows_cpu_core.pyx](../../montador_windows_cpu_core.pyx), [diretor_windows_core.pyx](../../diretor_windows_core.pyx), [gerar_anime_core.pyx](../../gerar_anime_core.pyx), [detect_faces_core.pyx](../../detect_faces_core.pyx), [extract_frames.py](../../extract_frames.py), [gerar_karaoke_core.pyx](../../gerar_karaoke_core.pyx), [transcrever_audio_core.pyx](../../transcrever_audio_core.pyx), [epidemic_mcp_core.pyx](../../epidemic_mcp_core.pyx), [alterar_voz.py](../../alterar_voz.py) | Removido `/mnt/beegfs` hardcoded em `diretor_windows_core.pyx` e adicionado fallback `openai-whisper`; temp wav em `tempfile.mkstemp(...)` (`gerar_anime_core.pyx`); download atômico `.part` + `os.replace` com `timeout=60` (`detect_faces_core.pyx`); guarda `fps <= 0` (`30.0`); `PATH` prepend com `SELETOR_BIN_DIR`; `os.listdir(script_dir)` em `alterar_voz.py`. |
| **Assets, Drive & Autoposter** | [search_visuals_core.pyx](../../search_visuals_core.pyx), [download_drive_file.py](../../download_drive_file.py), [sync_assets_core.pyx](../../sync_assets_core.pyx), [upload_master_lote_core.pyx](../../upload_master_lote_core.pyx), [upload_youtube_core.pyx](../../upload_youtube_core.pyx), [upload_tiktok_core.pyx](../../upload_tiktok_core.pyx), [runtime_deps_store.py](../../packaging/msix/runtime_deps_store.py) | `sys.path` local no `download_drive_file.py`; `assets.dat` em `SELETOR_DATA_DIR` / `SELETOR_BIN_DIR`; resolução absoluta de scripts em `upload_master_lote_core.pyx`; remoção de `wmic.exe` via `winreg` + PowerShell `ProductVersion`; perfis/screenshots em `SELETOR_DATA_DIR`; guarda Store Opção A + `SE_OFFLINE=true`; retorno `False` para lista vazia no `runtime_deps_store.py`. |

---

## 7. Eliminação de CWD Relativo & Padronização UTF-8 (Camada C++)

Todos os pontos residuais que abriam arquivos em caminhos relativos ao CWD ou convertiam strings via ANSI (`fs::path(str)` / `.string()` / `.ToStdString()`) foram migrados para `AppPaths::DataFile(...)` / `AppPaths::ResolveAsset(...)` e `fs::u8path(...)` / `.u8string()` / `.ToUTF8()`:

- **Diálogos e RAG:** [RagProfileDialog.h](../../RagProfileDialog.h), [TitulosDialog.h](../../TitulosDialog.h), [BlockReuseDialog.cpp](../../BlockReuseDialog.cpp), [ValidationDialog.cpp](../../ValidationDialog.cpp).
- **Serviços e Motor de Vídeo:** [ConfigManager.cpp](../../ConfigManager.cpp), [ThemeManager.cpp](../../ThemeManager.cpp), [AssetManager.cpp](../../AssetManager.cpp), [VisualAssetManager.cpp](../../VisualAssetManager.cpp), [WatermarkManager.cpp](../../WatermarkManager.cpp), [TemplateManager.cpp](../../TemplateManager.cpp), [MediaScanner.cpp](../../MediaScanner.cpp), [AudioProcessor.cpp](../../AudioProcessor.cpp), [AnimeAnimator.cpp](../../AnimeAnimator.cpp), [FFmpegBuilder.cpp](../../FFmpegBuilder.cpp), [PostProcessor.cpp](../../PostProcessor.cpp), [ScriptGenerator.cpp](../../ScriptGenerator.cpp), [ContentEnhancer.cpp](../../ContentEnhancer.cpp), [BlockProcessor.cpp](../../BlockProcessor.cpp), [TimelineBuilder.cpp](../../TimelineBuilder.cpp), [VideoCutter.cpp](../../VideoCutter.cpp), [seletor_impl.cpp](../../seletor_impl.cpp).
- **Interface (Painéis e Botões):** [gui_main.cpp](../../gui_main.cpp) (playlists, previews de intro/legenda/marca, `OnGenerateTitle`, `OnCloseWindow` protegido), [PanelGeral.cpp](../../PanelGeral.cpp), [PanelFonte.cpp](../../PanelFonte.cpp), [PanelMusic.cpp](../../PanelMusic.cpp), [PanelFilters.cpp](../../PanelFilters.cpp), [PanelVideo.cpp](../../PanelVideo.cpp), [PanelAudio.cpp](../../PanelAudio.cpp), [PanelExtras.cpp](../../PanelExtras.cpp), [PanelVisuals.cpp](../../PanelVisuals.cpp), [PanelExtracao.cpp](../../PanelExtracao.cpp), [ShortFactures.cpp](../../ShortFactures.cpp), [BotaoAcao.cpp](../../BotaoAcao.cpp), [BotaoToggle.cpp](../../BotaoToggle.cpp).

---

## 8. Empacotamento MSIX (`packaging/msix/`) & Scripts de Build

### 8.1 Manifesto e Assets (`AppxManifest.xml` & `generate_assets.ps1`)
- **[AppxManifest.xml](../../packaging/msix/AppxManifest.xml):**
  - Ícones apontam para **`StoreAssets\...`** (evitando colisão case-insensitive NTFS com `assets\` de mídia em runtime).
  - `TargetDeviceFamily` atualizado para `MinVersion="10.0.17763.0"` e **`MaxVersionTested="10.0.26100.0"`** (Windows 11 24H2).
- **[generate_assets.ps1](../../packaging/msix/generate_assets.ps1):**
  - Gera **9 PNGs** em `packaging/msix/StoreAssets/` a partir de `logo.jpeg`: `StoreLogo.png` (50x50), `StoreLogo.scale-200.png` (100x100), `Square44x44Logo.png` (44x44), `Square44x44Logo.targetsize-44_altform-unplated.png` (44x44), `Square150x150Logo.png` (150x150), `Square150x150Logo.scale-200.png` (300x300), `Wide310x150Logo.png` (310x150), `Wide310x150Logo.scale-200.png` (620x300) e `StoreListing_300x300.png` (300x300).

### 8.2 Orquestrador MSIX ([build_msix.ps1](../../packaging/msix/build_msix.ps1))
1. **Validação estrita de identidade/versão:** exige `Version` no padrão `^\d+\.\d+\.\d+\.0$` e bloqueia GUID dummy (`00000000-0000-0000-0000-000000000000`) ou placeholders `__*__`, salvo quando `-AllowDevIdentity` for explicitamente informado em testes locais.
2. **Compilação limpa:** executa `make clean_store && make store -j$(nproc)` (propagando `DEV_MODE_PASSWORD_HASH` do ambiente se definido).
3. **Staging limpo (`dist_store/`):** copia runtime de `dist/` excluindo `gui_seletor.exe` (do site), `GetMyHWID.exe`, `AutoCutter_Colab.py`, `vm_compiler.py`, `manifest.json`, `*.cp311-*.pyd`, `*.pyc`, `license.dat`, logs, perfis e segredos; executa purga recursiva de `__pycache__`, `*.pyc` e `*.cp311-*.pyd` **excluindo explicitamente `python_embed\`** para preservar todas as extensões nativas PEP 3149 (`*.cp311-win_amd64.pyd`) e caches `.pyc` pré-compilados.
4. **Policy Gates 10.2.2:** substitui `runtime_deps.py` por [runtime_deps_store.py](../../packaging/msix/runtime_deps_store.py), escaneia todos os `.py` de `dist_store/` contra `pip install` / `-m pip`, e escaneia os bytes ASCII de `dist_store/gui_seletor.exe` para garantir ausência de `"pip install"`, `"UpdateDialog"` e `"VersionChecker"`.
5. **Seed RAG isolado & Smoke Test Runtime:** executa `rag_profiles.py ensure` com `PYTHONDONTWRITEBYTECODE=1`, `SELETOR_BIN_DIR=$storeDistDir` e `SELETOR_DATA_DIR` temporário, copiando de volta apenas `database/rag_profiles.tsv`; em seguida, valida a presença de `*.cp311-*.pyd` em `python_embed\Lib\site-packages` e executa o gate de importação (`MSIX Runtime Smoke OK`) para `numpy`, `torch`, `torchaudio`, `soundfile`, `fastembed`, `google.generativeai`, `cv2`, `PIL`, `onnxruntime`, `numba` e `audio_separator` antes do `MakeAppx.exe`.
6. **Runtime checklist & Manifesto XML-escaped:** verifica `gui_seletor.exe`, `ffmpeg.exe`, `ffprobe.exe`, `yt-dlp.exe`, `deno.exe`, `cacert.pem`, `python_embed\python.exe`, `runtime_deps.py`, `models_mirror.json`, `StoreAssets\StoreLogo.png` e `database\rag_profiles.tsv`; lê e grava `AppxManifest.xml` em UTF-8 sem BOM escapando valores com `[System.Security.SecurityElement]::Escape(...)`.

### 8.3 Build Tradicional ([build_release.bat](../../build_release.bat)) e Teste Local ([test_install_local.ps1](../../packaging/msix/test_install_local.ps1))
- **[build_release.bat](../../build_release.bat):** agora copia `ffprobe.exe` para `%DIST_DIR%`, remove `vm_compiler.py` e duplicatas `*.cp311-*.pyd` no `%DIST_DIR%` (mantendo os `.pyd` versionados no Git intactos), apaga `*.d` no clean de objetos C++ e propaga `DEV_MODE_PASSWORD_HASH` quando definido.
- **[test_install_local.ps1](../../packaging/msix/test_install_local.ps1):** ordena `.msix` por `LastWriteTime -Descending`, lê `Publisher` diretamente de `AppxManifest.xml` dentro do ZIP `.msix` selecionado (`ZipFile::OpenRead`) e filtra certificados locais não expirados (`$_.NotAfter -gt (Get-Date)`).

---

## 9. Verificação Automatizada & Checklist Operacional

### 9.1 Suítes Automatizadas no Repositório
- **Dual-Build `AppPaths` (C++17 EXE vs Store):**
  ```bash
  g++ -std=c++17 -Wall -Wextra -I. tests/test_app_paths_dual_build.cpp AppPaths.cpp -o /tmp/test_app_paths_exe && /tmp/test_app_paths_exe
  g++ -std=c++17 -Wall -Wextra -DMICROSOFT_STORE_BUILD -I. tests/test_app_paths_dual_build.cpp AppPaths.cpp -o /tmp/test_app_paths_store && /tmp/test_app_paths_store
  ```
- **Suítes C++17 existentes:** [tests/test_dev_mode_manager.cpp](../../tests/test_dev_mode_manager.cpp) (`7/7`) e [tests/test_processing_progress.cpp](../../tests/test_processing_progress.cpp) (`7/7`).
- **Auditoria Estática & Packaging Tests (`pytest`):**
  ```bash
  pytest tests/test_store_compliance_audit.py tests/test_dev_mode_docs_and_win32.py tests/test_processing_modal_contracts.py packaging/msix/test_publish_store.py -v
  ```
- **Compilação cruzada Win64 + auditoria binária:**
  ```bash
  x86_64-w64-mingw32-g++-posix -std=c++17 -DMICROSOFT_STORE_BUILD -c PythonBridge.cpp -o /tmp/check_store_PythonBridge.o
  ! strings /tmp/check_store_PythonBridge.o | grep -i "pip install"
  ```

### 9.2 Checklist Operacional (GitHub Secrets & Partner Center)
1. **Secrets obrigatórios para gerar MSIX oficial:** `MSIX_IDENTITY_NAME`, `MSIX_PUBLISHER`, `MSIX_PUBLISHER_DISPLAY`.
2. **Secret opcional de hardening:** `DEV_MODE_PASSWORD_HASH` (quando ausente, mantém o hash padrão funcional sem quebrar o CI).
3. **Secrets para envio automático ao Partner Center:** descritos em [Arquitetura_deploy_automatico_microsoft_store.md](./Arquitetura_deploy_automatico_microsoft_store.md).
4. **Partner Center — Listagem e Certificação:** usar `packaging/msix/StoreAssets/StoreListing_300x300.png`, URL de privacidade `https://shorts-factory-ai.github.io/privacidade.html`, justificativa da capacidade `runFullTrust` e chave de licença de teste em **Notas para certificação**.
