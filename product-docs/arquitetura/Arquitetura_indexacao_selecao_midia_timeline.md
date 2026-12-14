# 🎬 Arquitetura Técnica: Indexação de Mídias, Embeddings Multimodais (SigLIP 2 / BLIP), Vínculo Generativo 1:1 e Construção Inteligente da Timeline

Este documento descreve a arquitetura **Bimodal** ponta a ponta do subsistema de **Indexação, Seleção Visual Multimodal e Montagem da Timeline** do **Shorts Factory AI / Seletor de Conteúdo**, detalhando como o motor opera tanto na **Via Vetorial de Recuperação** (`origemImagens == 0`: pastas locais validadas em baixo nível por `MediaScanner.cpp`, vetorizadas em espaço visão–texto por `siglip2_engine_core.pyx` / `indexar_midia_core.pyx` / `ranquear_midia_core.pyx` e selecionadas com diversidade **MMR** nos Modos A e B) quanto na **Via Generativa Determinística 1:1** (`origemImagens == 1`: cenas geradas sob medida pelo motor Gemini Storyboard IA documentado em [Arquitetura_geracao_imagens_sinteticas_ia.md](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/docs/arquitetura/Arquitetura_geracao_imagens_sinteticas_ia.md)), inclusive combinando ambas no **Modo Híbrido** (`Fotos IA + Vídeos Locais`) antes da renderização final (`BlockProcessor.cpp`).

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Arquitetura Bimodal de Imagens** | **`0 = Pasta Local` (*Vector Retrieval*) vs. `1 = IA Gemini` (*Direct 1:1 Slot Binding*)** | Elimina o antigo fluxo Selenium (que embaralhava cenas geradas ou reindexava imagens recém-criadas); fotos locais usam busca vetorial SigLIP 2 + MMR, enquanto fotos IA vinculam `scene_k.jpg ➔ slot_k` diretamente com *bypass* total de CPU/RAM do SigLIP 2. |
| **Cache Técnico de Mídia** | **Lazy Loading $O(1)$ em `.cache_midia.txt` (`HIDDEN \| SYSTEM`)** | Indexa `Nome\|TamanhoBytes\|Integro\|Orientacao` por diretório, evitando reabrir milhares de arquivos quando o tamanho permanece inalterado. |
| **Validação e Orientação *Low-Level*** | **Magic Numbers (4 bytes) + Parser Binário de Cabeçalhos** | Detecta imagens corrompidas e extrai `width`/`height` direto dos headers binários (`IHDR` PNG, `DIB` BMP, `SOF0..15` JPEG) **sem decodificar pixels**. |
| **Aceleração de Varredura & Pool Persistente** | **Early Exit (Inéditos) + Retenção no `mediaPool` + Win32 UTF-16 Fallback** | Mantém todas as mídias íntegras em `mediaPool` (permitindo que `TimelineBuilder` reinicie `.historico_midia.txt` automaticamente quando todas as fotos já foram usadas em rodadas anteriores), enquanto o *Early Exit* contabiliza apenas inéditas. |
| **Motor Semântico Padrão (`semanticEngine = 0`)** | **SigLIP 2 Split ONNX (`vision_model_quantized` + `text_model_int8`, 768d)** | Nativamente multilíngue (PT-BR, EN, ES via `tokenizer.json` Gemma), dispensa tradução, carrega apenas a torre necessária (metade da RAM) e unifica **fotos locais e cenas internas de vídeos** no mesmo espaço vetorial. |
| **Disponibilidade & Controle de Pesos** | **Cascata em 3 Níveis + Mirror Próprio no GitHub (`models-v1`) + SHA-256** | **1.** Local 100% offline (`local_files_only=True`) ➔ **2.** Mirror próprio (`models_mirror.json`, pacote `245,3 MB` validado por SHA-256 + proteção *Zip Slip*) ➔ **3.** Fallback upstream Hugging Face / PyTorch. |
| **Indexação de Vídeos por Cena** | **PyAV *Keyframe Seek* (passo 5s) + *Mean Pooling* de 3 frames (25%/50%/75%)** | Salta direto para *keyframes* via `stream.time_base` (fallback OpenCV), gerando vetores `float16[768]` por janela `[start, end]` em `.media_vectors.npz` + `.media_index.json` com gravação atômica oculta. |
| **Fila Multi-Pasta & *Data Flywheel*** | **Fila FIFO Thread-Safe (`BackgroundTagger`, `BELOW_NORMAL_PRIORITY_CLASS`)** | Pré-indexa `Img 1/2` e `Vid 1/2` em background ao selecionar pastas e indexa automaticamente no pós-render as imagens exportadas pelo Storyboard IA para o **Acervo Local** (`aiExportDir`). |
| **Seleção Modos A & B + MMR Nativo** | **Score Calibrado (*Modality Gap*) + Excess-Similarity MMR em C++ (`semantic_vecs.bin`)** | 1 chamada Python por bloco (`ranquear_midia.py`) exporta Top-K estratificado adaptativo (`clamp(slots * 3, 200, 1000)`) + `float32[M×768]`; C++ lê pares `SLOT|` com parser *zero-allocation* (`std::from_chars`), calcula MMR em microssegundos (piso `0.55`), centra cortes `[start, end]` semânticos e aplica a ambos os Modos A e B (50/50). |
| **Reaproveitamento Seletivo & *Pinning*** | **`BlockReuseDialog` (`BlockReusePolicy`) + `last_video_cuts.txt`** | Ao reprocessar bloco com `block_N_final.mp4`, o modal na *UI Thread* permite preservar Roteiro/Áudio, Imagens IA, mídias Pixabay e travar os mesmos cortes de vídeo (via *pinning* determinístico 1:1 em `last_video_cuts.txt` + *bypass* `ignoreVideoSegmentHistory` sem alterar `.historico_segmentos.txt` global). |
| **Planejamento Unificado de Cenas (SSOT)** | **`TimelineBuilder::planBlockSlots()` + `mergeNarrationSlotsToMax()`** | Compartilhado entre `BlockProcessor` e `TimelineBuilder`: segmenta legendas `.SRT`/`.ASS` em finais de frase (`. ! ? …`), aplica teto opcional de custo (`qtdImg`) e garante compensação exata de `xfade` (`+1.0s`) / `velocidadeVideo`. |
| **Modo Híbrido Cross-Engine (`tipoMidia == 2`)** | **Pares = Fotos IA (1:1) + Ímpares = Vídeos Locais (SigLIP 2 + MMR)** | Quando `origemImagens == 1` e `tipoMidia == 2`, gera fotos IA apenas para os slots pares (**cortando o custo de API em 50%**) enquanto os slots ímpares continuam usando busca vetorial SigLIP 2 + MMR nos vídeos locais (Modos A e B). |
| **Retrocompatibilidade (`semanticEngine = 1/2`)** | **Legado (`BLIP + banco_tags.txt + traduzir_tags.py`) ou Desativado** | Seletor na aba **Filtros** (`PanelFilters.cpp`) preserva 100% do fluxo legado para fotos locais e o modo puramente aleatório/orientação. |

---

## 2. Diagrama de Fluxo Ponta a Ponta (Arquitetura Bimodal)

```mermaid
flowchart TD
    subgraph UI_BG["1. Gatilho Multi-Pasta & Data Flywheel (PanelFonte.cpp & BackgroundTagger.cpp)"]
        PICK["Selecao de Pasta Img 1/2 ou Vid 1/2\nOU Exportacao pos-render de aiExportDir"] --> BGT["BackgroundTagger (Fila FIFO Thread-Safe)\n• CreateProcessA BELOW_NORMAL_PRIORITY_CLASS\n• SigLIP2: indexar_midia.py (vision_model_quantized)\n• Legado: gerar_tags.py + traduzir_tags.py"]
        BGT --> VSTORE["Indice Vetorial Oculto por Pasta\n• .media_vectors.npz (float16[N,768])\n• .media_index.json (nome, fileSize, [ini,fim])"]
    end

    subgraph ORCH["2. Audio em 1o Lugar + Planejamento SSOT (BlockProcessor.cpp)"]
        BP["BlockProcessor::processar()\n• Audio/TTS/YouTube/Local -> m_duracaoVideo exata\n• SubtitleManager::lerParaMemoria() (.SRT + .ASS)"]
        SLOTS["TimelineBuilder::planBlockSlots()\n• buildNarrationSlots() + mergeNarrationSlotsToMax(qtdImg)"]
        GEN{"origemImagens == 1\ne tipoMidia != 1 ?"}
        AIGEN["gerar_imagens.py --manifest\n• Estagio 1: Storyboard Director + Elenco\n• Estagio 2: 4 Modelos Nano Banana + Cache SHA-256\n• Grava ai_scenes/ + ai_scenes_map.txt"]
        SCAN["MediaScanner::scan()\n• .cache_midia.txt, .historico_midia.txt, .historico_segmentos.txt\n• Early Exit (ineditos) + bgThread / Win32 UTF-16"]
        ENH["ContentEnhancer::ensureSemanticIndexIfNeeded()\n• Fotos locais (apenas se origemImagens == 0)\n• Videos locais (sempre que tipoMidia != 0)"]
        BP --> SLOTS --> GEN
        GEN -->|"Sim (IA Gemini)"| AIGEN --> SCAN
        GEN -->|"Nao (Pasta Local)"| SCAN
        SCAN --> ENH
    end

    subgraph RANK["3. Ranqueamento Vetorial em Lote (Apenas Pastas Locais Ativas)"]
        RPY["TimelineBuilder::prepareSemanticRanking() -> ranquear_midia.py\n• 100% Bypass se bloco for 100% Fotos IA (zero RAM/CPU ONNX!)\n• No Hibrido (Fotos IA + Videos Locais): ranqueia apenas Videos!\n• Exporta semantic_matches.txt + semantic_vecs.bin"]
    end

    subgraph TL["4. Montagem Bimodal e Materializacao (TimelineBuilder.cpp)"]
        DIRECT{"100% Fotos IA?\n(origemImagens==1 e sem Videos)"}
        MODOG["Via Generativa 1:1 (loadGeneratedAiScenes)\n• Vincula scene_k.jpg -> slot_k em ordem cronologica\n• Zero shuffle, zero colisao de historico\n• Duracao individual + pad xfade (+1.0s)"]
        MODE{"Pasta Img 2 ou\nPasta Videos 2 preenchida?"}
        MODOA["Modo A: Fonte Unica (build)\n• Hibrido IA: Pares = aiScenes[k] | Impares = Video SigLIP2+MMR\n• Pasta Local: Hibrido (+50k) > PenVideo > Orient (+1k) > SigLIP2+MMR"]
        MODOB["Modo B: Balanceado 50/50 (buildBalancedTimeline)\n• Hibrido IA: Pares = aiScenes[k] | Impares = Video A<->B SigLIP2+MMR\n• Pasta Local: Alterna Pasta A <-> Pasta B com melhor score + MMR"]
        SLOT["Videos: corte semantico centralizado [ini,fim]\n• Checa .historico_segmentos + in-flight\n• Fallback: findNonOverlappingSlot() 3 fases"]
        MAT["Materializacao Fisica Compartilhada\n• Parallax em lote (cache por durMs) / copia img_N\n• Corte FFmpeg vid_N (velocidadeVideo)\n• relatorio_imagens.txt + historicos"]
    end

    subgraph RENDER["5. Renderizacao Final (BlockProcessor.cpp & FilterGraph.cpp)"]
        FINAL["proc_i.mp4 (zoompan quadros exatos) -> concat / xfade 1.0s\nLegendas + Avatar/PiP + Aura + Marca + audio_master.mp3 -> block_N_final.mp4"]
    end

    VSTORE -. "Reutilizado sem recarga" .-> ENH
    VSTORE --> RPY
    ENH --> RPY --> DIRECT
    DIRECT -->|"Sim"| MODOG --> MAT
    DIRECT -->|"Nao"| MODE
    MODE -->|"Nao"| MODOA --> SLOT
    MODE -->|"Sim"| MODOB --> SLOT
    SLOT --> MAT --> FINAL
    FINAL -. "Se aiExportDir definido (pos-render)" .-> PICK
```

---

## 3. Camada 1: Indexação Técnica, Cache Oculto e Integridade (`MediaScanner`)

### 3.1. Os 3 Arquivos de Estado Técnico por Diretório
Para manter estado persistente independente entre bibliotecas sem exigir banco de dados centralizado, `MediaScanner` grava 3 arquivos ocultos em cada pasta:

1. **`.cache_midia.txt`** ([MediaScanner.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/MediaScanner.cpp#L580-L633)):
   * Formato: `NomeDoArquivo|TamanhoEmBytes|IntegridadeOK(0/1)|Orientacao(0..3)`, atributos `FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM` no Windows (restaurado para `FILE_ATTRIBUTE_NORMAL` antes da escrita).
   * Consulta **$O(1)$** comparando `fileSize` sem abrir o arquivo.
2. **`.historico_midia.txt`** ([MediaScanner.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/MediaScanner.cpp#L381-L440)):
   * Lido com `fs::u8path` e higienização de `\r`. Todas as fotos íntegras entram em `mediaPool` (mesmo quando já constam em `.historico_midia.txt`), permitindo que o `TimelineBuilder` priorize fotos inéditas (`!mediaScanner.isUsed(item)`) e acione `resetHistory()` automaticamente caso todo o acervo de uma pasta já tenha sido consumido em execuções anteriores.
   * No modo **Geração com IA (`origemImagens == 1`)**, as cenas geradas em `temp_block_N/ai_scenes/` são vinculadas deterministicamente por slot e não dependem de filtragem por histórico.
3. **`.historico_segmentos.txt`** ([MediaScanner.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/MediaScanner.cpp#L444-L502)):
   * Registra cada corte no formato `NomeDoVideo|inicioSegundos|fimSegundos` sempre em tempo real do vídeo original.

### 3.2. Inspeção Binária *Low-Level*, *Early Exit* e Fallback Win32
* **`checkFileIntegrity()` ([L278-L303](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/MediaScanner.cpp#L278-L303)):** Magic Numbers nos 4 primeiros bytes (`FF D8` JPEG, `89 50 4E 47` PNG, `42 4D` BMP, `GIF`, `RIFF` WebP); arquivos `> 500 MB` dispensam leitura pesada.
* **`readImageOrientation()` ([L305-L358](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/MediaScanner.cpp#L305-L358)):** extrai `width`/`height` direto dos offsets binários (`IHDR`, `DIB`, `GIF`, marcadores JPEG `SOF0..15`) sem decodificar pixels (`1` Horizontal, `2` Vertical, `3` Quadrada, `0` Desconhecida).
* ***Early Exit* ([L70-L115](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/MediaScanner.cpp#L70-L115)):** contabiliza via snapshot *thread-safe* se o cache já possui `(duracaoVideo / duracaoMidia) + 5` itens **inéditos** (`!isUsed`); se sim, despacha `bgThread` em paralelo, caso contrário valida sincronamente. Fallback nativo Win32 UTF-16 (`FindFirstFileW`) garante suporte a pastas com acentos, emojis ou redes RDP (`\\tsclient\...`).

---

## 4. Camada 2: Indexação Semântica Multimodal (`SigLIP 2`), *Bypass* Generativo e Modo Legado (`BLIP`)

Controlada na aba **Filtros** ([PanelFilters.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFilters.cpp#L48-L90)) pelo seletor `choiceSemanticEngine` (`0 = SigLIP 2`, `1 = Legado BLIP`, `2 = Desativada`), persistida em `templates.ini` e `autosave_sessao.ini`.

### 4.1. Bifurcação Inteligente entre Pastas Locais (`origemImagens == 0`) e Fotos IA (`origemImagens == 1`)
Tanto `ContentEnhancer::ensureSemanticIndexIfNeeded()` ([ContentEnhancer.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.cpp#L225-L237)) quanto `TimelineBuilder::prepareSemanticRanking()` ([TimelineBuilder.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TimelineBuilder.cpp#L1458-L1466)) isolam o gatilho de fotos (`appConfig.origemImagens == 0`) do gatilho de vídeos (`appConfig.tipoMidia != 0`):
* **Bloco 100% Fotos IA (`origemImagens == 1` e `tipoMidia == 0`):** **100% de *bypass* do SigLIP 2 e do BLIP** (zero carregamento de `vision_model_quantized.onnx` ou `text_model_int8.onnx`, economizando ~380 MB de RAM e vários segundos de CPU, pois `scene_k.jpg` já foi sintetizada diretamente para o `slot_k`).
* **Bloco Híbrido (`origemImagens == 1` e `tipoMidia == 2`):** ignora indexação semântica nas fotos IA (`ai_scenes/`), mas **mantém 100% do SigLIP 2 ativo nas pastas de vídeos locais** (`caminhoVideos` / `caminhoVideos2`) para escolher os cortes dos slots ímpares!
* **Retroalimentação *Data Flywheel* (`aiExportDir`):** se o usuário preencheu `Acervo Local (Opcional)`, ao término da renderização ([seletor_impl.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/seletor_impl.cpp)) o `BackgroundTagger` indexa em background as cópias salvas nessa pasta, enriquecendo o índice `.media_vectors.npz` para futuros projetos em modo `Pasta Local`.

### 4.2. Motor Padrão — SigLIP 2 Split ONNX + Cascata de 3 Níveis ([siglip2_engine_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/siglip2_engine_core.pyx))
* **Torres Separadas (*Split Dual-Encoder*):** `vision_model_quantized.onnx` (94,6 MB — evita `ConvInteger` `int8` não suportado em CPU x86_64) é carregada exclusivamente durante a indexação; `text_model_int8.onnx` (283 MB) + `tokenizer.json` (Gemma 256k, `max_length=64`, *lowercase*) são carregados exclusivamente durante o ranqueamento.
* **Cascata de Entrega de Pesos:** **1.** Local 100% Offline (`models_cache/siglip2_onnx/`) ➔ **2.** Mirror Próprio no GitHub ([models_mirror.json](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/models_mirror.json), tag `models-v1`, validação SHA-256 + proteção *Zip Slip*) ➔ **3.** Fallback Upstream Hugging Face / PyTorch.
* **Índice Vetorial Portátil por Pasta (`FolderVectorIndex`):** `.media_vectors.npz` (`float16[N, 768]`) + `.media_index.json` gravados atomicamente via `.tmp` + `os.replace()` + atributo oculto Windows. Vídeos usam **PyAV *keyframe seek*** em janelas de `5.0s` com ***Mean Pooling* de 3 quadros (`25%`, `50%`, `75%`) + normalização L2**.

### 4.3. Modo Legado (`semanticEngine = 1`: BLIP + `traduzir_tags.py`)
* Mantido intacto para retrocompatibilidade em fotos locais: `gerar_tags_core.pyx` (`Salesforce/blip-image-captioning-base`, quarentena `arquivos_com_erro/`) + tradução opcional PT-BR Multi-Gateway em `traduzir_tags_core.pyx`.

---

## 5. Camada 3: Planejamento SSOT, Vínculo Generativo 1:1, Seleção com MMR e Materialização (`TimelineBuilder`)

### 5.1. Planejamento Unificado de Cenas (`planBlockSlots()`, `buildNarrationSlots()` & `mergeNarrationSlotsToMax()`)
1. **Parser Universal `.SRT` + `.ASS` ([SubtitleManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/SubtitleManager.cpp#L133-L250)):** carrega legendas `.srt` e `.ass` (Karaokê), limpando tags `{...}` / `\N` após as 9 primeiras vírgulas de `Dialogue:` e preservando pontuação original.
2. **Fonte Única de Verdade (`TimelineBuilder::planBlockSlots()`):** chamado tanto pelo `BlockProcessor` (antes de invocar `gerar_imagens.py`) quanto pelo `TimelineBuilder::build()`:
   * Com `syncCutsToNarration == true`, fecha cortes em finais de frase fortes (`.`, `!`, `?`, `…`) ou pausas (`>= 0.40s`), garantindo cobertura contínua `[0.0, duracaoVideo]` e texto puro sem vazamento entre cenas.
   * Quando `origemImagens == 1` e `qtdImg > 0`, aciona `mergeNarrationSlotsToMax(slots, maxTotalSlots)` (usando `qtdImg * 2` no Modo Híbrido com vídeos locais), fundindo iterativamente os pares adjacentes de menor duração combinada e priorizando fronteiras suaves (`!isStrongBoundary`).

### 5.2. Via Generativa Determinística 1:1 (`loadGeneratedAiScenes()`)
Quando `origemImagens == 1`, `TimelineBuilder` carrega `temp_block_N/ai_scenes_map.txt` (gerado por [gerar_imagens_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_imagens_core.pyx) — ver [Arquitetura_geracao_imagens_sinteticas_ia.md](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/docs/arquitetura/Arquitetura_geracao_imagens_sinteticas_ia.md)):
* **Bloco 100% Fotos IA (`tipoMidia == 0`, ou `tipoMidia == 2` sem vídeos locais):** percorre `aiScenes[0 .. M-1]` em **ordem cronológica estrita** (sem `std::shuffle`), calculando `renderDur = netDur + (needsOverlapPad ? 1.0 : 0.0)` e gravando auditoria `[Gemini IA | Elenco: ...] [Sync dur=...s]`.
* **Bloco Híbrido (`tipoMidia == 2` com `Pasta Vídeos 1` e/ou `Pasta Vídeos 2`):** nos turnos pares (`Foto`), vincula diretamente a cena `aiSceneBySlot[dynSlotIdx]`; nos turnos ímpares (`Vídeo`), executa integralmente o motor vetorial abaixo (Modo A ou Modo B 50/50)!

### 5.3. Via Vetorial — Calibração *Modality Gap* + Excess-Similarity MMR (Modos A & B)
Para fotos locais (`origemImagens == 0`) e vídeos locais (`tipoMidia != 0`):
* **Relevância Semântica Soberana (`0..10.000`):** `relPts = clamp(cosSim * 40000.0, 0, 10000)` (`+400` pts por `+0.01` de cosseno).
* **Desempates Suaves (*Soft Tie-Breakers*):** quando `SigLIP 2` está ativo, nenhuma mídia relevante é expulsa por histórico (`isUsed = -150`, reuso na timeline `-600`/`-300`, MMR `-mmrPen * 400.0`, orientação `+250`).
* **Gate *Fail-Closed* (`minSemanticCosine = 0.10`, `strictSemanticQuality = true`):** configurável na aba **Filtros** (`PanelFilters.cpp`); aborta o bloco com diagnóstico detalhado se algum slot permanecer abaixo do mínimo.
* **Recorte Semântico de Vídeos (`resolveSemanticMatch()` + `findNonOverlappingSlot()`):** centraliza `[cutStart, cutStart + durCorte]` no segmento livre de maior cosseno validado contra `.historico_segmentos.txt` e *in-flight*, com cache `videoDurationCache`.

### 5.4. Compensação Temporal (`xfade` / `velocidadeVideo`) e Materialização Física Compartilhada
Ambas as vias (Generativa 1:1 e Vetorial Local) convergem para a mesma etapa física final:
* Cada clipe após o primeiro recebe `+1.0s` de duração bruta quando `infiniteZoom` (`xfade` 1.0s) está ativo; vídeos aplicam `sourceCutDur = renderDur * velVid` (com resto autocorrígivel para vídeos curtos).
* [FilterGraph.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/FilterGraph.cpp#L93-L94) calcula quadros exatos (`std::round(durItem * 30.0)`) no `zoompan`, o Parallax opera em lote com cache indexado por duração (`cache_parallax_<stem>_<durMs>ms.mp4`) e `relatorio_imagens.txt` audita a origem exata de cada clipe.

---

## 6. Camada 4: Orquestração e Montagem Final no Bloco (`BlockProcessor`)

Em [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp) e [seletor_impl.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/seletor_impl.cpp):
1. **Áudio e Duração Sempre Primeiro:** gera/baixa áudio e legenda (`.srt`/`.ass`), mede `m_duracaoVideo` real e aplica efeitos vocais, preservando `tts_cache/` e `ai_img_cache/` em `temp_block_N/`.
2. **Ramo Generativo (quando `origemImagens == 1`):** carrega legendas em memória (acionando fallback Whisper se necessário), planeja cenas via `TimelineBuilder::planBlockSlots()`, serializa `ai_storyboard_request.json` e invoca `gerar_imagens.py --manifest`.
3. **Varredura, Índice sob Demanda e Timeline:** executa `MediaScanner::scan()` ➔ `ContentEnhancer::ensureSemanticIndexIfNeeded()` ➔ `TimelineBuilder::build()`.
4. **Renderização e Pós-Processamento:** gera `audio_master.mp3` + Avatar/PiP opcional, renderiza `proc_i.mp4` via `FilterGraph`, concatena (`concat` / `xfade`), queima legendas e entrega `block_N_final.mp4` — disparando ao final o `BackgroundTagger` sobre eventuais pastas `aiExportDir`.

---

## 7. Mapeamento dos Arquivos da Arquitetura

* **[Arquitetura_geracao_imagens_sinteticas_ia.md](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/docs/arquitetura/Arquitetura_geracao_imagens_sinteticas_ia.md), [gerar_imagens_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_imagens_core.pyx) & [gerar_imagens.py](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_imagens.py):** Documentação dedicada e motor Cython de dois estágios (*Storyboard Director* + 4 modelos *Nano Banana*), Elenco Visual, cache SHA-256 em 2 níveis e exportador de Acervo Local.
* **[siglip2_engine_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/siglip2_engine_core.pyx), [indexar_midia_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/indexar_midia_core.pyx), [ranquear_midia_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ranquear_midia_core.pyx) & [models_mirror.json](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/models_mirror.json):** Motor SigLIP 2 Split ONNX + cascata 3 níveis (`models-v1`), `FolderVectorIndex` atômico, indexador PyAV e ranqueador em lote (`semantic_vecs.bin`).
* **[MediaScanner.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/MediaScanner.h) & [MediaScanner.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/MediaScanner.cpp):** Varredura com fallback Win32 UTF-16, `.cache_midia.txt`, Magic Numbers, leitura binária de orientação, *Early Exit* por inéditos e retenção de pool para auto-reset de `.historico_midia.txt`.
* **[BackgroundTagger.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BackgroundTagger.h) & [BackgroundTagger.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BackgroundTagger.cpp):** Fila FIFO multi-pasta thread-safe (`BELOW_NORMAL_PRIORITY_CLASS`) acionada pelos pickers locais e pelo pós-render do *Data Flywheel* (`aiExportDir`).
* **[Models.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h), [PanelFonte.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.h), [PanelFonte.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp), [PanelFilters.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFilters.cpp), [PanelVideo.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelVideo.cpp) & [TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp):** Controles de origem (`Pasta Local` vs. `Geração com IA`), Elenco Visual (`CharacterRef` / `CharacterRefsB64`), Seleção Semântica e sincronia por frases.
* **[SubtitleManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/SubtitleManager.cpp), [TimelineBuilder.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TimelineBuilder.h), [TimelineBuilder.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TimelineBuilder.cpp), [FilterGraph.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/FilterGraph.cpp), [ContentEnhancer.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.cpp), [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp) & [seletor_impl.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/seletor_impl.cpp):** Parser `.SRT`/`.ASS`, `planBlockSlots()`, `mergeNarrationSlotsToMax()`, vínculo determinístico 1:1 (`loadGeneratedAiScenes()`), motor MMR Modos A e B, `zoompan` dinâmico e orquestração multi-bloco.
