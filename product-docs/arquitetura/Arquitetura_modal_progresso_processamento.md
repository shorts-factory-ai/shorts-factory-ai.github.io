# ⏳ Arquitetura Técnica: Modal Moderno de Progresso do Processamento (Círculo de Porcentagem, Fases ao Vivo e Cancelamento Seguro)

Este documento descreve a arquitetura do **Modal Moderno de Acompanhamento de Processamento** do **Shorts Factory AI / Seletor de Conteúdo**, projetado para oferecer visibilidade clara ao usuário final quando o console do Modo Desenvolvedor está fechado — exibindo um **círculo de progresso com porcentagem e fase ativa no centro**, checklist limpo de fases, barra linear, cancelamento seguro de subprocessos e tela de resumo final com ações rápidas (`Abrir Pasta` e `Concluir`).

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Motor de Estado Desacoplado** | **`ProcessingProgress` ([ProcessingProgress.h](../../ProcessingProgress.h) / [.cpp](../../ProcessingProgress.cpp))** | Estado global protegido por `std::mutex` e `std::atomic<bool>` sem dependência de wxWidgets. Permite instrumentação segura por *worker threads* e testes unitários nativos em C++17. |
| **Indicador Hero Circular** | **`CircularProgressPanel` com `wxGraphicsContext` + `wxAutoBufferedPaintDC`** | Desenha anel anti-aliased com arco de progresso suave (`-π/2` horário), segmento orbital animado, cor por estado e **porcentagem + nome curto da fase centralizados** dentro do círculo. |
| **Visual Limpo (Sem Log Bruto)** | **Checklist de fases + card de atividade + barra linear** | Mantém o modal legível para o usuário final sem exibir caixa de texto de log bruto; todas as mensagens técnicas continuam drenadas silenciosamente para `PanelPreview` e `logs/session.log`. |
| **Execução Assíncrona Segura** | **`std::thread` no backend + `wxTimer` (100 ms) na GUI** | Evita travamento da interface gráfica durante `PROCESSAR` (`OnStart`) e `Prévia do Bloco` (`OnBlockPreview`), mantendo a barra responsiva e o botão de cancelamento ativo. |
| **Marshalling de Diálogos no Meio do Fluxo** | **`ShowRoteiroDialogSafe` via `wxTheApp->CallAfter` + `std::promise`/`std::future`** | Quando o bloco usa geração de roteiro por IA, a abertura do `RoteiroDialog` é despachada com segurança para a *main thread* do wxWidgets, bloqueando apenas a *worker thread* até a aprovação. |
| **Cancelamento Seguro de Subprocessos** | **Win32 Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) + `TerminateJobObject` + `ProcessingCancelledException`** | Em [PythonBridge.cpp](../../PythonBridge.cpp), a espera do processo filho usa *polling* de 200 ms sobre `IsCancelRequested()`, encerrando toda a árvore (`cmd → python → ffmpeg`) e abortando o pipeline de forma limpa. |
| **Resumo Final Integrado** | **Transição inline no próprio modal (`TransitionToSummary`)** | Ao concluir com sucesso, exibe o tempo total e o nome do arquivo com botões **`Abrir Pasta`** (`explorer.exe /select`) e **`Concluir`**, eliminando `wxMessageBox` redundante. |

---

## 2. Diagrama de Fluxo e Concorrência

```mermaid
flowchart TD
    subgraph UI["Main Thread (wxWidgets GUI)"]
        TRIG["SeletorFrame::OnStart()\nou OnBlockPreview()"] --> PRE["Validações e diálogos pré-voo\n(Roteiro vazio, RAG Profile, BlockReuseDialog)"]
        PRE --> DLG["ProcessingProgressDialog::ShowModal()\n1. BeginSession()\n2. Inicia worker std::thread\n3. Inicia wxTimer (100 ms)"]
        DLG --> TIMER["OnTimer (100 ms)\n- DrainLogs() -> PanelPreview\n- GetSnapshot() -> CircularProgressPanel\n- Atualiza checklist e barra linear"]
        CANCEL_BTN["Clique em Cancelar / Botão X"] -->|"Confirmação Sim"| REQ["ProcessingProgress::RequestCancel()"]
        TIMER -->|"workerFinished && terminal"| SUMMARY["Tela de Resumo Final\nSucesso: Abrir Pasta + Concluir\nCancelado/Erro: Fechar"]
    end

    subgraph WORKER["Worker Thread (Backend C++17)"]
        RUN["iniciar_processamento() +\nfinalizar_processamento() / preview_bloco_backend()"] --> PHASES["BlockProcessor::processar()\nEmite SetPhase / SetSubProgress /\nMarkPhaseCompleted / MarkPhaseSkipped"]
        PHASES -->|"Roteiro IA (quando na worker)"| MARSHAL["ShowRoteiroDialogSafe()\nCallAfter -> wxTheApp -> std::future"]
        PHASES --> BRIDGE["PythonBridge::RunCommandWin32OrPosix()\nJob Object + WaitForSingleObject(200 ms)"]
        BRIDGE -->|"IsCancelRequested()"| KILL["TerminateJobObject + TerminateProcess\nthrow ProcessingCancelledException"]
    end

    REQ -. "atomic bool" .-> BRIDGE
    MARSHAL -. "Exibe modal na GUI" .-> UI
    PHASES -. "Snapshot + Logs" .-> TIMER
```

---

## 3. Modelo de Fases e Cálculo de Porcentagem

### 3.1. Fases do Pipeline (`ProcessingPhase`)
1. `Preparing` (**Preparação do ambiente** — peso `5%` no modo completo / `6%` na prévia)
2. `ScriptAndAudio` (**Roteiro e Áudio** — peso `15` / `87`)
3. `MetadataAndSubtitles` (**Metadados e Legendas** — peso `10` / `87`)
4. `VisualMedia` (**Mídia Visual (IA / Pixabay / Acervo)** — peso `20` / `87`)
5. `SemanticAndTimeline` (**Seleção Semântica e Timeline** — peso `12` / `87`)
6. `AudioMasterAndAvatar` (**Áudio Master e Avatar** — peso `8` / `87`)
7. `RenderingClips` (**Renderização de Clipes e Bloco** — peso `22` / `87`, com sub-progresso `clipe i / N`)
8. `StitchingFinal` (**União Final do Vídeo** — peso `8%`, omitida na prévia de bloco único)

### 3.2. Garantias do Cálculo
- **Monotonicidade:** durante `Running` e `Cancelling`, a porcentagem nunca retrocede e fica limitada ao teto de `99%` até a conclusão definitiva (`FinishSuccess` crava `100%` e congela o cronômetro `elapsedSeconds`).
- **Cache Hit & Remux Rápido:** fases puladas via `MarkPhaseSkipped` (ex.: `"Cache 0s"`, `"Visual inalterado"`, `"Reutilizado"`) contabilizam integralmente o peso da etapa para que o círculo avance de forma contínua mesmo em reprocessamentos instantâneos.

---

## 4. Pontos de Entrada na Interface

* **Botão `PROCESSAR` ([gui_main.cpp](../../gui_main.cpp)):** `SeletorFrame::OnStart` mantém todas as interações pré-voo na *main thread*, executa `iniciar_processamento` + `finalizar_processamento` dentro do `ProcessingProgressDialog` com `isSingleBlockPreview = false` e carrega o vídeo final via `CallAfter` após `wxID_OK`.
* **Prévia de Bloco ([gui_main.cpp](../../gui_main.cpp)):** `SeletorFrame::OnBlockPreview` executa `preview_bloco_backend` com `isSingleBlockPreview = true` e `totalBlocks = 1`, atualizando a timeline e o player ao concluir.

---

## 5. Mapeamento dos Arquivos da Arquitetura

* **[ProcessingProgress.h](../../ProcessingProgress.h) & [ProcessingProgress.cpp](../../ProcessingProgress.cpp):** Máquina de estados *thread-safe*, cálculo de porcentagem por fase/bloco/sub-progresso, fila de logs (`EmitLog`/`DrainLogs`) e flag atômica de cancelamento.
* **[ProcessingProgressDialog.h](../../ProcessingProgressDialog.h) & [ProcessingProgressDialog.cpp](../../ProcessingProgressDialog.cpp):** Modal wxWidgets tematizado (`ThemeManager`), painel `CircularProgressPanel`, barra linear, checklist de fases, confirmação de cancelamento e resumo final (`Abrir Pasta` / `Concluir`).
* **[PythonBridge.cpp](../../PythonBridge.cpp):** Loop de espera de 200 ms com Job Object Win32 (`TerminateJobObject` + `TerminateProcess`) e atualização da atividade atual.
* **[ScriptGenerator.cpp](../../ScriptGenerator.cpp):** Helper `ShowRoteiroDialogSafe` usando `wxTheApp->CallAfter` + `std::promise`/`std::future`.
* **[seletor_impl.cpp](../../seletor_impl.cpp) & [BlockProcessor.cpp](../../BlockProcessor.cpp):** Instrumentação das 8 fases, sub-progresso por clipe, redirecionamento *thread-safe* de logs (`SafeLog`/`SafeBlockLog`) e propagação de `ProcessingCancelledException`.
* **[gui_main.cpp](../../gui_main.cpp) & [Makefile](../../Makefile):** Integração em `OnStart` e `OnBlockPreview` e inclusão dos novos `.cpp` no build.
* **[tests/test_processing_progress.cpp](../../tests/test_processing_progress.cpp) & [tests/test_processing_modal_contracts.py](../../tests/test_processing_modal_contracts.py):** Testes unitários C++17 (progressão monotônica, cache 0s, sub-progresso, concorrência de logs, cancelamento e falha) e verificação estrutural/documental via `pytest`.
