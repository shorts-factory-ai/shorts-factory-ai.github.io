# 🧩 Arquitetura Técnica: Sistema de Blocos Dinâmicos (1–30), Isolamento de Execução e Autosave Atômico de Sessão

Este documento descreve a arquitetura ponta a ponta do subsistema de **Blocos Dinâmicos de Edição** do **Shorts Factory AI / Seletor de Conteúdo**, abrangendo o ciclo de vida visual na interface gráfica C++ (`wxWidgets`), a gestão de estado e persistência atômica resistente a quedas de energia (`autosave_sessao.ini`), o mapeamento de roteiros locais por bloco e a orquestração de renderização isolada no backend (`BlockProcessor.cpp` e `seletor_impl.cpp`).

---

## 1. Visão Geral e Decisões Arquiteturais

Cada vídeo produzido no sistema é composto por **1 até 30 blocos sequenciais independentes** (`Bloco 1` .. `Bloco 30`). Cada bloco pode possuir mídia, filtros, música, estilo de legenda, voz neural e roteiro próprios, sendo renderizado em diretório isolado e unido no final via *FFmpeg Concat Demuxer*.

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Alocação de Blocos na UI** | **Lazy Instantiation (`1` inicial ➔ `MAX_BLOCOS = 30`)** | Elimina a alocação estática de 10 blocos no boot (reduzindo de 60 para 6 sub-painéis iniciais) e triplica a escala máxima do editor. |
| **Gatilho `+ Adicionar Bloco`** | **Sentinel Tab + `wxEVT_LISTBOOK_PAGE_CHANGING` (`Veto` + `CallAfter`)** | Mantém o botão visualmente integrado à barra lateral abaixo do último bloco sem risco de reentrância no `SysListView32` do Win32. |
| **Remoção e Renumeração** | **Remoção com Confirmação + Reindexação Contínua** | Botão `Remover Bloco` (desabilitado no `Bloco 1`) exclui o bloco, renumera abas (`Bloco 1..N`), reindexa `m_cachedTimelines` e reexibe `+ Adicionar Bloco` se `< 30`. |
| **Roteiro Local por Bloco** | **Binding Bidirecional (`m_activeEditorBlockIndex` + `ChangeValue`)** | Cada `BlockEditorPanel` armazena seu próprio `m_roteiroLocal`, sincronizado com o `Editor de Roteiro` ao digitar ou alternar abas. |
| **Persistência de Sessão** | **Atomic Write-Through (`FlushFileBuffers` + `MoveFileExW`)** | Salva o estado completo em `autosave_sessao.ini.tmp`, descarrega fisicamente no SSD/HD e faz troca atômica NTFS — imune a quedas de energia. |
| **Otimização de Disco** | **Dirty-Check em RAM (`wxMemoryOutputStream`) + Snapshots *Read-Only*** | Compara o INI serializado em memória antes de gravar (0 I/O ocioso) e desativa efeitos colaterais de histórico (`persistSideEffects = false`). |
| **Indicador Visual de Status** | **Win32 Subclassing (`SetWindowSubclass` + `NM_CUSTOMDRAW` / `CDDS_ITEMPOSTPAINT`)** | Pinta borda fina `1px` + faixa sólida direita `5px` em **Verde** (ativo) ou **Vermelho** (desativado + texto suavizado) nas abas dos blocos sem alterar o layout compacto nem quebrar seleção/tema, com limpeza em `WM_NCDESTROY`. |
| **Isolamento de Render** | **Sandbox Directory per Block (`temp_block_0` .. `temp_block_29`)** | Garante que áudios, legendas e clipes intermediários de um bloco nunca colidam com os de outro bloco. |
| **União em Lotes (Opcional)** | **`stitchRenderedDisabledBlocks = false` (sempre desativada no startup) + Validação MP4 `ftyp`** | Permite unir blocos desativados já renderizados em disco (`block_i_final.mp4 > 10 KB` + header `ftyp`) na ordem exata `1..N` sem reprocessar IA/FFmpeg quando ativada conscientemente na aba **Geral**. |
| **Stream Remuxing & Cache de Bloco (`< 1s`)** | **Particionamento `visual_sig` × `audio_sig` (`128-bit`, `block_render_meta.txt`) + `-c:v copy`** | Quando apenas música/volumes/*ducking* mudam, re-mixa `audio_master.mp3` e substitui só a trilha de áudio via `-c:v copy -c:a aac` em **~1s** (sem recodificar H.264 4K). Em blocos determinísticos 100% inalterados, reutiliza `block_i_final.mp4` em **`0s`**. |

---

## 2. Diagrama de Arquitetura (Ciclo de Vida UI ➔ Autosave Atômico ➔ Renderização)

```mermaid
flowchart TD
    subgraph UI ["1. Interface Dinâmica (gui_main.cpp & BlockEditorPanel.cpp)"]
        LB["wxListbook (notebookConfig)<br/>• 0: Geral (+ Botão 'Novo Projeto')<br/>• 1..N: Bloco 1 .. Bloco N (1 <= N <= 30)<br/>• N+1: '+ Adicionar Bloco' (Sentinel Tab)<br/>• Demais: Mídia, Extrator, Cortes IA, Publicar"]
        ADD["OnTabChanging() ➔ event.Veto() ➔ CallAfter(AddNewBlock)<br/>• InsertPage(1+N, Bloco N+1)<br/>• Oculta sentinela se N == 30"]
        REM["OnBlockRemove(idx) [Confirmação wxYES_NO]<br/>• DeletePage(idx+1) & erase(m_blockPanels)<br/>• Renumera Blocos + Reindexa m_cachedTimelines<br/>• Reinsere sentinela se N < 30"]
        BEP["BlockEditorPanel (Composite Widget)<br/>• Barra: [Habilitar] [Copiar Anterior] [Preview] [Remover]<br/>• 6 Abas: Fonte, Vídeo, Filtros, Música, Legendas, Áudio<br/>• Estado interno: m_blockIndex & m_roteiroLocal"]
    end

    subgraph PERSIST ["2. Autosave Atômico à Prova de Queda de Energia (TemplateManager.cpp)"]
        TRIG["Triplo Gatilho<br/>1. Heartbeat Timer (5s)<br/>2. Eventos Estruturais (Add/Remove/Tab/Start)<br/>3. Fechamento (wxEVT_CLOSE_WINDOW)"]
        SNAP["Snapshot Read-Only em RAM<br/>• GetProjectConfigFromUI(persistSideEffects = false)<br/>• wxMemoryOutputStream (UTF-8 + Base64 RoteiroLocal)"]
        DIRTY{"Buffer == m_lastSessionBytes?"}
        NOOP["Ignora (0 bytes de I/O no SSD)"]
        NTFS["Commit Físico Atômico Win32<br/>1. CreateFileW('autosave_sessao.ini.tmp')<br/>2. WriteFile + FlushFileBuffers()<br/>3. MoveFileExW(REPLACE_EXISTING | WRITE_THROUGH)<br/>➔ autosave_sessao.ini"]
    end

    subgraph EXEC ["3. Execução Multi-Bloco Isolada (seletor_impl.cpp & BlockProcessor.cpp)"]
        LOOP["finalizar_processamento()<br/>• Itera projectConfig.blocks (1..30)<br/>• Desativado + stitchRenderedDisabledBlocks == false ➔ Pula<br/>• Desativado + true + MP4 ftyp válido ➔ Reutiliza block_i_final.mp4"]
        SANDBOX["BlockProcessor::processar(bc, i)<br/>• Pasta isolada: temp_block_i/ + block_render_meta.txt<br/>• Gate 128-bit: Cache 0s | Stream Remux -c:v copy (<1s) | Render Completo<br/>• Entrega: temp_block_i/block_i_final.mp4"]
        STITCH["Stitching Final (FFmpeg Concat Demuxer)<br/>• Une todos os block_i_final.mp4<br/>• Entrega: video_final.mp4"]
    end

    LB -- "Clique em '+ Adicionar Bloco'" --> ADD
    LB -- "Botão 'Remover Bloco'" --> REM
    LB --- BEP
    ADD --> TRIG
    REM --> TRIG
    TRIG --> SNAP
    SNAP --> DIRTY
    DIRTY -- "Sim (Ocioso)" --> NOOP
    DIRTY -- "Não (Alterado)" --> NTFS
    BEP -- "Botão PROCESSAR" --> LOOP
    LOOP --> SANDBOX
    SANDBOX --> STITCH
```

---

## 3. Camada 1: Composição e Gestão Dinâmica dos Blocos na UI

### 3.1. Estrutura Hierárquica de um Bloco (`BlockEditorPanel`)
Cada item em `std::vector<BlockEditorPanel*> m_blockPanels` encapsula:
* **Barra Superior de Controle:**
  * `m_chkEnabled` (*"Habilitar este Bloco"*): ativa/desativa o `wxNotebook` interno e define se o bloco entra na renderização final.
  * `m_btnCopy` (*"Copiar do Anterior"*): desabilitado quando `m_blockIndex == 0`; clona todas as propriedades e o `roteiroLocal` do bloco `index - 1`.
  * `btnPreview` (*"Preview Deste Bloco"*): invoca `preview_bloco_backend()` apenas para o bloco atual.
  * `m_btnRemove` (*"Remover Bloco"*): desabilitado quando `m_blockIndex == 0` (garante sempre ao menos 1 bloco no projeto); dispara `onRemoveBlock(m_blockIndex)`.
* **Sub-Notebook de 6 Abas Técnicas:** `PanelFonte`, `PanelVideo`, `PanelFilters`, `PanelMusic`, `PanelSubtitle` e `PanelAudio`.
* **Estado Privado por Bloco:** `m_blockIndex` (atualizado dinamicamente via `SetBlockIndex(int)`) e `m_roteiroLocal` (sincronizado com a aba `"Editor de Roteiro"` do `PanelPreview`).

### 3.2. Operação da Aba Sentinela `+ Adicionar Bloco`
No `wxListbook` (`notebookConfig`), o índice das páginas segue a invariante:
* `0`: Aba **Geral** (`m_panelGeral`).
* `1` .. `N`: Blocos ativos (`Bloco 1` .. `Bloco N`, onde `1 <= N <= 30`).
* `N + 1` *(enquanto `N < 30`)*: Aba sentinela `m_pageAddBlock` rotulada `"+ Adicionar Bloco"`, estilizada em negrito e cor de destaque em `UpdateAddBlockTabStyle()`.
* Demais índices: `Mídia`, `Extrator`, `Cortes IA` e `Publicar`.

Quando `OnTabChanging` detecta seleção na aba `m_pageAddBlock`:
1. Chama `event.Veto()` para cancelar a troca de aba antes que o painel vazio seja pintado.
2. Protegido pela trava `m_isAddingBlock`, agenda `CallAfter([this]() { AddNewBlock(); m_isAddingBlock = false; })` para executar fora da pilha de mensagens `LVN_ITEMCHANGED` do Windows.
3. `AddNewBlock()` insere o novo `BlockEditorPanel` na posição `1 + m_blockPanels.size()` (deslocando `+ Adicionar Bloco` uma posição para baixo), remove a sentinela via `RemovePage()` ao atingir `MAX_BLOCOS = 30`, seleciona o novo bloco e garante visibilidade vertical via `lv->EnsureVisible(...)`.

### 3.3. Indicadores Visuais Verde/Vermelho na Barra Lateral (`NM_CUSTOMDRAW`)
Para permitir identificação instantânea dos blocos ativos sem abrir aba por aba, o `SeletorFrame` instala um subclassing Win32 seguro (`SetWindowSubclass` em `notebookConfig->GetHWND()`, removido em `WM_NCDESTROY`, linkado com `-lcomctl32`):
* Intercepta `WM_NOTIFY` (`NM_CUSTOMDRAW`) vindo do `SysListView32` (`GetListView()`), chamando `DefSubclassProc` primeiro em `CDDS_PREPAINT` / `CDDS_ITEMPREPAINT` para preservar 100% do tema e fontes do `wxWidgets`, e devolvendo `| CDRF_NOTIFYPOSTPAINT`.
* Em `CDDS_ITEMPOSTPAINT`, para abas de bloco (`1 <= itemIdx <= m_blockPanels.size()`), lê `IsBlockEnabled()`, alinha `rc.right = clientRc.right` e desenha via GDI (`FrameRect` `1px` + `FillRect` `5px` no canto direito, liberando `DeleteObject(hBrush)`): **Verde** (`RGB(46,204,113)` escuro / `RGB(34,160,88)` claro) quando ativo e **Vermelho** (`RGB(231,76,60)` escuro / `RGB(210,58,45)` claro) + texto suavizado quando desativado.
* O callback `BlockEditorPanel::onEnabledChanged` aciona `UpdateAddBlockTabStyle()` + `lv->Refresh()` em tempo real a cada clique no checkbox.

---

## 4. Camada 2: Autosave Atômico e Recuperação de Sessão (`TemplateManager`)

### 4.1. Formato do Arquivo `autosave_sessao.ini`
O arquivo é armazenado ao lado do executável (`<exe_dir>/autosave_sessao.ini`) em UTF-8 puro, com `SetExpandEnvVars(false)`:
* **`[/Projeto]`:** Guarda `NumBlocos` (`1..30`), `ActiveBlockIdx`, `CaminhoDestino`, `Idioma`, `Formato`, `Resolucao`, configurações de legenda dupla, `CrossfadeBlocks`, chaves de API e parâmetros de publicação.
* **`[/Bloco_0]` .. `[/Bloco_{N-1}]`:** Guarda os 95+ campos completos de cada bloco via `WriteConfigGroup()`, acrescidos de `Enabled` (`0`/`1`) e `RoteiroLocalB64` (texto do roteiro local codificado via `wxBase64Encode`, preservando quebras de linha, acentos e emojis sem quebrar o parser INI).

### 4.2. Protocolo de Gravação Resistente a Quedas de Energia
1. **Leitura Pura sem Efeitos Colaterais:** O autosave chama `GetProjectConfigFromUI(false)`, desativando gravações de arquivos de histórico e manipulações de comboboxes nos painéis `PanelFonte`, `PanelFilters`, `PanelVideo` e `PanelGeral`.
2. **Dirty-Check em Memória RAM:** A configuração é serializada em `wxMemoryOutputStream` e comparada byte a byte com `m_lastSessionBytes`. Caso idêntica (e `forceWrite == false`), nenhuma chamada ao sistema de arquivos é feita.
3. **Commit Físico + Swap Atômico (Win32 NTFS):**
   * Grava integralmente em `autosave_sessao.ini.tmp` via `CreateFileW` + `WriteFile`.
   * Chama `FlushFileBuffers(hFile)` para forçar a transferência física dos dados do *Page Cache* do kernel para o armazenamento não-volátil.
   * Substitui o arquivo principal via `MoveFileExW(tmp, dst, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)`.

### 4.3. Recuperação Automática e Reset (`Novo Projeto`)
* **No Startup (`RestoreSavedSession`):** Antes de ativar o timer de 5 segundos, o `SeletorFrame` carrega `autosave_sessao.ini`, recria automaticamente a quantidade exata de blocos salvos (`1..30`), restaura todos os campos e roteiros locais e registra a recuperação no painel de log.
* **Botão `Novo Projeto` (`OnNewProject`):** Localizado na aba `Geral` ao lado dos controles de template. Mediante confirmação explícita do usuário, remove os blocos extras, substitui o `Bloco 1` por uma instância limpa, esvazia o `Editor de Roteiro` e chama `ClearProjectSession()` para remover `autosave_sessao.ini`.

---

## 5. Camada 3: Orquestração e Isolamento no Backend (`BlockProcessor`)

O backend de processamento é 100% agnóstico quanto à quantidade de blocos:
1. `GetProjectConfigFromUI(true)` coleta todos os `N` blocos (`1..30`) em `ProjectConfig::blocks`, propagando as configurações globais (`opcaoFormato`, `opcaoResolucao`, `idioma`, `caminhoDestino`) e preservando o `roteiroLocal` individual de cada bloco.
2. Em `seletor_impl.cpp` (`finalizar_processamento`), um laço percorre `projectConfig.blocks`:
   * Blocos ativos (`enabled == true`) são processados por `BlockProcessor::processar(blocks[i], i, projectDir, logCtrl)`.
   * Blocos desativados (`enabled == false`) são ignorados por padrão (`stitchRenderedDisabledBlocks == false`, sempre zerada ao abrir o app e em *Novo Projeto*). Quando o usuário marca explicitamente **`Unir Blocos Já Renderizados`** na aba **Geral**, o backend verifica `temp_block_i/block_i_final.mp4` via `isValidRenderedMp4()` (`> 10 KB` + caixa ISO BMFF `ftyp` nos bytes `4..7`) e inclui o arquivo diretamente em `blockVideos` na posição `i` sem reprocessar IA/TTS/FFmpeg.
3. Cada bloco `i` cria seu diretório sandbox `temp_block_i/` (limpando artefatos antigos como `audio_bg.mp3`, `legenda.srt`, `legenda.ass` e `video_final.mp4`), executa toda a esteira audiovisual e exporta `temp_block_i/block_i_final.mp4` acompanhado do manifesto atômico `block_render_meta.txt` (`visual_sig`, `audio_sig`, `mp4_size`, `intro_dur`, `video_dur` e `timelineLabels`):
   * **Reuso Instantâneo de Bloco (`0s` CPU):** em modos visuais determinísticos (`origemImagens == 1 || semanticEngine != 2`), se `visual_sig`, `audio_sig` e `mp4_size` permanecerem idênticos, `block_i_final.mp4` é reutilizado sem invocar o FFmpeg.
   * **Container Stream Remuxing (`-c:v copy`, `< 1s` mesmo em 4K):** se `visual_sig` permanecer idêntica mas `audio_sig` mudar (troca de música de fundo, ajuste de volumes `volMusic`/`volNarration`/`volSfx` ou toggle de *Audio Ducking*), o backend pula 100% da preparação/codificação visual, executa apenas o `AudioProcessor` e remuxa `-map 0:v:0 -map 1:a:0 -c:v copy -c:a aac` em escrita atômica (`block_i_final.remux.mp4` ➔ `block_i_final.mp4`), preservando `15360 tbn` para o `Stitching Final`.
4. Ao iniciar um novo render ou preview, `PanelPreview::UnloadMedia()` destrói/recria a instância COM do `wxMediaCtrl` em `< 2ms`, liberando no kernel do Windows (`CloseHandle`) qualquer `video_final.mp4` ou `block_i_final.mp4` carregado na rodada anterior. Ao final, todos os `block_i_final.mp4` gerados com sucesso são listados em `concat_list.txt` e concatenados sem re-encoding (`-c copy -fflags +genpts -movflags +faststart`) em `video_final.mp4` — com *fallback* automático para `video_final_YYYYMMDD_HHMMSS.mp4` caso um player externo (ex.: VLC) esteja bloqueando o arquivo principal.

---

## 6. Mapeamento dos Arquivos da Arquitetura

* **[gui_main.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp) & [Makefile](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Makefile):** Criação sob demanda (`CreateBlockPanel`, `AddNewBlock`), aba sentinela (`OnTabChanging`, `UpdateAddBlockTabStyle`), indicadores Verde/Vermelho via Win32 `BlockListbookSubclassProc` (`-lcomctl32`), remoção com renumeração (`OnBlockRemove`), sincronia do `Editor de Roteiro`, triplo gatilho de autosave (`OnTimerAutosave`, `SaveSessionNow`, `OnCloseWindow`), `RestoreSavedSession` e `OnNewProject`.
* **[BlockEditorPanel.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockEditorPanel.h) & [BlockEditorPanel.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockEditorPanel.cpp):** Container composto do bloco, `IsBlockEnabled()`, callback `onEnabledChanged`, botão `Remover Bloco`, `SetBlockIndex()` e estado privado `m_roteiroLocal`.
* **[PanelGeral.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.h), [PanelGeral.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.cpp) & [Models.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h):** Checkbox global **`Unir Blocos Já Renderizados`** (`stitchRenderedDisabledBlocks = false` por padrão) e `SetStitchRenderedBlocks()`.
* **[TemplateManager.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.h) & [TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp):** Serialização unificada (`WriteConfigGroup`/`ReadConfigGroup`), persistência atômica `WRITE_THROUGH` (`SaveProjectSession`, `LoadProjectSession`, `ClearProjectSession`) e reset seguro de `stitchRenderedDisabledBlocks = false` no startup.
* **[PanelFonte.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp), [PanelFilters.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFilters.cpp) & [PanelVideo.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelVideo.cpp):** Snapshots *read-only* (`saveHistory`/`saveKeys = false`) e consistência UTF-8.
* **[seletor_impl.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/seletor_impl.cpp) & [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp):** Iteração dinâmica sobre `projectConfig.blocks`, validação MP4 `ftyp` (`isValidRenderedMp4`) para reaproveitamento opcional de blocos desativados em disco, isolamento `temp_block_i/` e *stitching* final.
