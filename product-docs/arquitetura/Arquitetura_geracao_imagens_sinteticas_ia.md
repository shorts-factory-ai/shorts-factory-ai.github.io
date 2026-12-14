# 🎨 Arquitetura Técnica: Geração de Imagens Sintéticas por IA (Gemini Storyboard Multimodal), Elenco Visual por Personagem e Cache SHA-256

Este documento detalha a arquitetura ponta a ponta do subsistema de **Geração Nativa de Imagens Sintéticas e Direção de Storyboard Multimodal** do **Shorts Factory AI / Seletor de Conteúdo** (`origemImagens == 1`), cobrindo desde o cadastro do **Elenco Visual** na interface gráfica C++ (`PanelFonte.cpp`, `Models.h`, `TemplateManager.cpp`), o planejamento temporal sincronizado à locução (`BlockProcessor.cpp`, `TimelineBuilder.cpp`) e o motor compilado em Cython de dois estágios (`gerar_imagens_core.pyx`), até o cache endereçado por conteúdo (`ai_img_cache/`) e a retroalimentação automática da biblioteca local (*Data Flywheel*).

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Elenco Visual Dinâmico (*Visual Cast Sheet*)** | **Lista `std::vector<CharacterRef>` (até 20 personagens/bloco) + Miniaturas `32x32`** | Suporta tanto diálogos multi-falante (`[NARRADOR]`, `[P1]`..`[P20]`) quanto histórias em 3ª pessoa narradas por 1 única voz onde vários personagens (`Elena`, `Marcos`, `Dr. Silva`) são declarados na fala. |
| **Persistência de Elenco e Sessão** | **Codificação `CharacterRefsB64` (Base64 UTF-8 sobre `nome\tcaminho\n`) + `AiBatchMode`** | Gravado dentro de `WriteConfigGroup()` ([TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp)), garantindo imunidade a acentos/barras e persistência simultânea em `templates.ini` e `autosave_sessao.ini` (com migração automática de `RefImgPath` legado). |
| **Matriz de Motores Ativos (5 Modelos)** | **Família Oficial *Nano Banana* (`google-genai`, Zero `g4f`, Zero Selenium)** | Oferece explicitamente os 5 tiers ativos (`nanobanana21` padrão, `flash31_lite`, `flash31`, `pro3` e `gemini25`), todos com suporte validado a `generateContent` e `batchGenerateContent`. |
| **Modo de Disparo Estrito (`Tempo Real` vs. `Batch -50%`)** | **`aiBatchMode = 0` (Síncrono) ou `1` (Gemini Batch API Assíncrono `-50%`)** | Garante **Soberania Estrita de Custos**: no modo Batch (`1`), reduz em 50% todos os tokens com deduplicação de elenco via *Files API* (`TTL 40h`), *checkpointing* não-idempotente (`batch_active_*.json`) e zero degradação silenciosa para tarifa cheia. |
| **Faixa Horizontal *Filmstrip* + Curadoria Cirúrgica** | **`wxScrolledWindow` (`wxHSCROLL`) + `--inspect-scene` / `--reroll-scene` / `--rehydrate-only`** | Exibe miniaturas lado a lado sem distorção (*letterbox* `9:16`/`16:9`/`1:1`) e permite regenerar **apenas 1 cena defeituosa** em `~3–6s` (com edição de prompt e `model_override` opcional), preservando `100%` do cache nas outras `N-1` fotos, no Parallax 3D das `N-1` cenas (`0ms`) e `0s` nos blocos vizinhos via `ai_reroll_state.txt` condicional. |
| **Soberania de Custos (*Strict Model Pinning*)** | **Zero Fallback Cruzado entre Faixas de Preço** | O motor testa exclusivamente o ID escolhido (e seu próprio alias `-preview` em caso de `404`), nunca saltando silenciosamente de um modelo Flash (`~$0.034/img`) para o Pro (`~$0.134/img`). |
| **Direção em 2 Estágios (*Multimodal Storyboard*)** | **Estágio 1: Gemini Flash + Thumbnails `512px` ➔ Estágio 2: Síntese por Cena** | Enviar miniaturas leves (`512px` RGB EXIF-corrigidas) no Estágio 1 impede que o diretor textual escreva descrições físicas que contradigam a foto real do personagem antes de injetar as âncoras `1536px` no Estágio 2. |
| **Resolução de Pronomes e Tags de Falante** | **Cruzamento `roteiro_gerado.txt` (`full_script`) × Slots `.SRT`/`.ASS`** | Como o Whisper transcreve apenas as palavras faladas (sem `[P1]:`/`[P2]:`), enviar o `full_script` junto às janelas temporais permite identificar exatamente quem fala ou é referido por *"ele/ela"* em cada cena. |
| **Ancoragem Seletiva de Identidade** | **Injeção Condicional de `PIL.Image` (`0` a `4` personagens/cena)** | Anexa na chamada `generate_content` do Estágio 2 **apenas** as fotos de referência dos personagens presentes naquela cena específica, deixando planos de paisagem/ambiente livres de retratos forçados. |
| **Conformidade *Sampling Parameter Lockout*** | **`GenerateContentConfig` Isolado por Estágio** | Endpoints *Nano Banana* rejeitam `temperature`, `topP`, `topK` e `seed` com `HTTP 400 INVALID_ARGUMENT`; o Estágio 2 envia estritamente `response_modalities=["IMAGE"]` e `ImageConfig(aspect_ratio=...)`. |
| **Cache Endereçado por Conteúdo (2 Níveis)** | **SHA-256 do Storyboard JSON + SHA-256 por Cena (`ai_img_cache/`)** | Re-renderizar mudando fonte/cor da legenda, música ou zoom custa **$0.00 / 0ms de rede**; trocar a foto de apenas 1 personagem regenera somente as cenas em que ele atua. |
| **Controle de Custo & Economia Híbrida** | **Teto `Limite Imagens (0..60)` + Filtro de Slots Pares no Modo Híbrido** | `0` acompanha 1:1 as frases da narração; `1..60` agrupa slots contíguos preferindo fronteiras suaves; e no Modo Híbrido (`Fotos + Vídeos`) gera apenas os slots pares (**50% de economia imediata de API**). |
| **Retroalimentação de Acervo (*Data Flywheel*)** | **Exportação Atômica para `Acervo Local` + `BackgroundTagger` (SigLIP 2)** | Opcionalmente copia cada cena inédita (`ia_<slug>_<hash8>.jpg`) para uma pasta persistente e dispara indexação vetorial SigLIP 2 em background após o render final. |

---

## 2. Diagrama de Fluxo Ponta a Ponta

```mermaid
flowchart TD
    subgraph UI_CFG["1. Configuracao e Persistencia (PanelFonte.cpp & TemplateManager.cpp)"]
        CAST["PanelFonte (Origem = Geracao com IA)\n• Seletor 4 Modelos Nano Banana (0..3)\n• Estilo Global + Limite Imagens (0=Auto | 1..60)\n• Elenco Visual (Nome/Tag + Foto Ref + Thumb 32x32)\n• Pasta Acervo Local (Opcional)"]
        INI["TemplateManager\n• CharacterRefsB64 + AiImageModel + AiExportDir\n• Salvo em templates.ini e autosave_sessao.ini"]
        CAST --> INI
    end

    subgraph ORCH["2. Preparacao Temporal Estrita (BlockProcessor.cpp & TimelineBuilder.cpp)"]
        AUD["1o Lugar Absoluto: Audio + Legenda\n• Gera/baixa audio_bg.mp3 + legenda (.srt/.ass)\n• Sonda m_duracaoVideo exata + Efeitos de Audio\n• Fallback Whisper automatico se faltar legenda"]
        PLAN["TimelineBuilder::planBlockSlots()\n• Sync ON: buildNarrationSlots() por frases (. ! ?)\n• Teto opcional: mergeNarrationSlotsToMax(qtdImg)\n• Modo Hibrido: seleciona apenas slots pares (Fotos)"]
        MAN["Serializa ai_storyboard_request.json (UTF-8 puro)\n• full_script (com tags [NARRADOR]/[P1]/[P2])\n• characters [{id, name, image_path}] + scenes"]
        AUD --> PLAN --> MAN
    end

    subgraph PY_ENGINE["3. Motor Multimodal em 2 Estagios (gerar_imagens_core.pyx)"]
        EXIF["Preparacao do Elenco (Pillow)\n• ImageOps.exif_transpose() -> RGB\n• SHA-256 dos bytes + thumb_512 + anchor_1536"]
        C1{"Cache Nivel 1 Hit?\nstoryboard_<sha256>.json"}
        STG1["Estagio 1: Storyboard Director (1 chamada/bloco)\n• Gemini Flash + thumbnails 512px + full_script\n• Resolve pronomes, continuidade e character_ids/cena\n• Fallback lexico deterministico se offline"]
        C2{"Cache Nivel 2 Hit?\nimg_<sha256>.jpg"}
        STG2["Estagio 2: Sintese Estrita por Cena\n• Modelo fixado (nanobanana21 | flash31_lite | flash31 | pro3)\n• Injeta APENAS anchor_1536 dos character_ids da cena\n• ImageConfig(aspect_ratio) sem temperature/seed\n• Retry 429/503 + 1 retry suavizado p/ IMAGE_SAFETY"]
        OUT["Grava ai_scenes/scene_XXX.jpg (JPEG Q95 4:4:4)\n+ ai_scenes_map.txt (slot|tStart|tEnd|arq|elenco)"]
        EXIF --> C1
        C1 -->|"Sim ($0.00)"| C2
        C1 -->|"Nao"| STG1 --> C2
        C2 -->|"Sim ($0.00)"| OUT
        C2 -->|"Nao"| STG2 --> OUT
    end

    subgraph BIND_FLY["4. Vinculo 1:1 na Timeline e Data Flywheel"]
        BIND["TimelineBuilder::loadGeneratedAiScenes()\n• Vinculo Direto 1:1 (zero shuffle, bypass SigLIP 2)\n• Preserva Parallax, xfade +1.0s e FilterGraph"]
        FLYWHEEL["Acervo Local (se aiExportDir definido)\n• Exporta ia_<slug>_<hash8>.jpg\n• Pos-render: BackgroundTagger indexa no SigLIP 2"]
        OUT --> BIND
        OUT --> FLYWHEEL
    end

    UI_CFG --> AUD
    MAN -->|"gerar_imagens.py --manifest"| EXIF
```

---

## 3. Matriz dos 5 Modelos Ativos de Imagem (`MAPA_MODELOS_IMAGEM`) — *Standard* vs. *Batch (`-50%`)*

O seletor **`Modelo Imagem IA`** (`choiceModeloImgIA` em [PanelFonte.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp)) mapeia `config.aiImageModel` (`0..4`) para 5 faixas estritas em [gerar_imagens_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_imagens_core.pyx), combináveis com `config.aiBatchMode` (`0 = Tempo Real` | `1 = Batch Assíncrono -50%`):

| Índice (`aiImageModel`) | Chave `model_tier` | IDs Permitidos no Tier (Sem Fallback Cruzado) | Custo `1K` **Síncrono (Standard)** | Custo `1K` **Batch API (`-50%`)** | Capacidade de Elenco e Indicação |
| :---: | :---: | :--- | :---: | :---: | :--- |
| **`0` *(Padrão)*** | `nanobanana21` | `gemini-nano-banana-2.1`, `-preview` | `~$0.067`/img (`1.120` tok @ `$60/1M`) | **`~$0.0336`/img** (`$30/1M`) | **Melhor equilíbrio geral:** fusão nativa de até 4 personagens distintos por cena com alta fidelidade facial e de vestimenta. |
| **`1`** | `flash31_lite` | `gemini-3.1-flash-lite-image`, `-preview` | `~$0.067`/img (`$0.50/1M` entrada) | **`~$0.0336`/img** (`$0.25/1M` entrada) | **Ultra-rápido e econômico:** ideal para blocos focados em cenários/objetos ou 1 personagem em alto volume. |
| **`2`** | `flash31` | `gemini-3.1-flash-image`, `-preview` | `~$0.067`/img (`1.120` tok @ `$60/1M`) | **`~$0.0336`/img** (`$30/1M`) | **Nano Banana 2 Clássico:** alternativa estável caso alguma conta/região ainda não exponha o endpoint `2.1`. |
| **`3`** | `pro3` | `gemini-3-pro-image`, `-preview` | **`~$0.134`/img** (`1.120` tok @ `$120/1M`; 4K `$0.24`) | **`~$0.0672`/img** (`$60/1M`; 4K `$0.12`) | **Tier Premium (*Thinking*):** raciocínio visual profundo para composições complexas ou resgate pontual de 1 cena via `Regenerar Imagem IA`. |
| **`4`** | `gemini25` | `gemini-2.5-flash-image` | **`~$0.039`/img** (`1.290` tok @ `$30/1M`) | **`~$0.0195`/img** (`$15/1M`) | **Menor Custo Unitário / Alta Disponibilidade:** alternativa econômica estável caso haja pico `503` ou restrição de cota nos endpoints `3.1`/`2.1`. |

---

## 4. Engenharia Multimodal em Dois Estágios (`gerar_imagens_core.pyx`)

### 4.1. Preparação do Elenco e Correção EXIF (`preparar_catalogo_elenco`)
Fotos tiradas com smartphones frequentemente gravam os pixels rotacionados em 90°/270° e dependem da tag `EXIF Orientation` para exibição correta. Antes de enviar qualquer imagem ao Gemini:
1. Lê os bytes brutos do arquivo e calcula `sha256` exato (`char_hash`) para invalidação automática do cache caso o usuário troque a foto mantendo o mesmo nome de arquivo.
2. Executa `ImageOps.exif_transpose(im).convert("RGB")`, garantindo orientação vertical/horizontal real dos rostos.
3. Gera duas representações em RAM:
   * **`thumb_512` (`<= 512px` LANCZOS):** enviada ao Estágio 1 (~258 tokens por personagem) para que o Diretor de Storyboard conheça a aparência real de cada personagem.
   * **`anchor_1536` (`<= 1536px` LANCZOS):** enviada ao Estágio 2 para preservar textura facial fina sem desperdiçar banda enviando arquivos brutos de 20–40 MB a cada cena.

### 4.2. Estágio 1 — *Storyboard Director* e Cruzamento `roteiro_gerado.txt` × Legendas
Quando o áudio passa pelo Whisper (`.srt` ou `.ass`), os marcadores de locução `[NARRADOR]:`, `[P1]:` e `[P2]:` não aparecem no texto da legenda. Por isso, o [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp) injeta no manifesto JSON tanto os **`scenes`** cronometrados da legenda quanto o **`full_script`** bruto (`roteiro_gerado.txt`).

Em **1 única chamada multimodal JSON** (`response_mime_type="application/json"`, com filtro `part.thought`), o Diretor:
* Inspeciona as miniaturas `512px` para jamais escrever prompts que contradigam gênero, idade, tom de pele ou cabelo das fotos de referência;
* Cruza cada frase cronometrada contra o `full_script` para resolver pronomes (*"ele"*, *"ela"*) e atribuir falas diretas (`[P1]`, `[P2]`);
* Mantém continuidade de época, cenário, clima e iluminação entre `scene_000` e `scene_{N-1}`;
* Proíbe textos, balões de fala ou marcas d'água na arte (`no text, no subtitles, no watermarks`), evitando colisão visual com as legendas queimadas pelo FFmpeg.

### 4.3. Estágio 2 — Ancoragem Seletiva, *Sampling Lockout* e Retentativa Suavizada
Para cada cena `idx`:
1. Filtra `valid_cids` (máx. `4` personagens presentes na cena). Se `valid_cids` for vazio (`[]`), gera a cena de paisagem/objeto **sem anexar retratos**, evitando que o modelo force rostos humanos onde a narração descreve apenas um local ou objeto.
2. Se houver personagens presentes, constrói cabeçalho explícito mapeando `Image 1 = 'Elena [P1]' (Ref C1), ...` seguido das respectivas imagens `anchor_1536`.
3. Envia `types.GenerateContentConfig(response_modalities=["IMAGE"], image_config=types.ImageConfig(aspect_ratio=aspect_ratio))` — omitindo deliberadamente `temperature`, `topP`, `topK` e `seed` para respeitar o *Sampling Parameter Lockout* da família *Nano Banana*.
4. Decodifica `part.inline_data.data` via `io.BytesIO` + Pillow e grava atomicamente (`.tmp` + `os.replace`) em JPEG RGB `4:4:4` (`quality=95, subsampling=0`), formato leve (~350–600 KB) e nativamente suportado pelo parser binário `SOF0` do `MediaScanner`.
5. **Cadência Anti-Rajada (`1.5s`) e Backoff de Reconciliação de *Monthly Spend Cap* (`300s`):** aplica intervalo suave de `1.5s` apenas após chamadas inéditas à API (`0.0s` em `CACHE HIT`) para evitar picos no *Preemptive Spend-Cap Pacer* do Google Cloud Billing. Em caso de HTTP `429` por `monthly spending cap`, aplica escalonamento dedicado `20s ➔ 40s ➔ 60s ➔ 80s ➔ 100s` (até 5 minutos totais, cobrindo a janela assíncrona de 60–120s do *billing ledger*) e emite diagnóstico explícito diferenciando *Paid Tier 1* de *AI Studio Monthly Spend Cap*. Em caso de falso positivo de filtro visual (`IMAGE_SAFETY` em cenas dramáticas/suspense), executa **1 retentativa automática suavizada** (`_suavizar_prompt_seguranca`) preservando as âncoras de personagem.

### 4.4. Modo Batch Assíncrono Estrito (`-50%` de Custo), *Files API* e *Checkpointing*
Quando `batch_mode == 1`, todas as cenas inéditas (*Cache Miss*) do bloco são agrupadas por `effective_tier` e enviadas em um único lote assíncrono (`client.batches.create`):
1. **Deduplicação de Elenco na *Files API* (`models_cache/gemini_files_cast_cache.json`):** cada `anchor_1536` necessário é enviado **1 única vez** (`client.files.upload`, `$0.00`) e reutilizado entre blocos por até `40h` sob chave `sha256(api_key)[:12]:char_sha256`.
2. **Endereçamento CAS no `.jsonl` (`key = img_hash`):** deduplica automaticamente cenas idênticas dentro do lote e mapeia cada linha de `responsesFile` (`batch_job.dest.file_name`, baixada em *streaming* via `io.BytesIO` com timeout de `300s`) direto para `ai_img_cache/img_<key>.jpg`.
3. **Checkpointing Não-Idempotente (`ai_img_cache/batch_active_<modelo>.json`):** gravado atomicamente imediatamente após `batches.create()`, permitindo reconexão a `$0.00` em caso de queda de energia/internet sem criar lote duplicado.
4. **Auto-Reparo Pós-Batch:** cenas isoladas retornadas sem imagem por `IMAGE_SAFETY` sofrem retentativa cirúrgica imediata via `_suavizar_prompt_seguranca` preservando o desconto de 50% nas demais.

### 4.5. Curadoria Visual *Filmstrip*, Regeneração Cirúrgica (`--reroll-scene`) e Retrocompatibilidade
* **Faixa Horizontal de Miniaturas ([PanelPreview.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelPreview.cpp)):** `wxScrolledWindow` horizontal (`wxHSCROLL`, `156px`) exibe cartões lado a lado com *letterbox* proporcional (`116×82px`), rolagem horizontal na rodinha do mouse (*Win32 Child-Window Wheel Bubbling*) e preview imediato no `Player de Mídia`.
* **Regeneração Cirúrgica (`--inspect-scene` / `--reroll-scene`):** abre diálogo editável com o `visual_prompt`, incrementa `reroll` (`0 ➔ 1`) e opcionalmente aplica `model_override` apenas naquela cena (`~3–6s` em Tempo Real), atualizando na hora a miniatura e o player.
* **Coerência Condicional e Blocos Pré-Existentes (`--rehydrate-only`):** grava `ai_reroll_state.txt` (hash condicional em `computeVisualSignature()`) e remove `block_render_meta.txt` apenas no bloco editado, preservando **`0,0s` CPU** nos blocos vizinhos intocados e **reuso de Parallax 3D em dupla camada (`0ms` C++ + `SHA-256` Cython)** nas outras `N-1` cenas. Em blocos pré-existentes (`v3.1.0`..`v3.1.2`) sem `ai_scenes/`, `--rehydrate-only` restaura as cenas do `ai_img_cache/` em `< 150ms` a `$0.00` preservando `mtime` via `shutil.copy2`.

---

## 5. Cache Endereçado por Conteúdo em Dois Níveis (`ai_img_cache/`)

O diretório `temp_block_N/ai_img_cache/` é **preservado entre execuções** pelo [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp) (assim como `tts_cache/`):

1. **Nível 1 (`storyboard_<sha256>.json` + `storyboard_latest_<script_key>.json`):** quando `full_script` está presente, utiliza **Ancoragem Canônica `v3`** (`SHA-256(full_script + slot_indices + style_prompt + idioma + aspect_ratio + sha256_elenco)`), omitindo a transcrição do Whisper para que **trocar a voz de qualquer personagem dê 100% `CACHE HIT` ($0.00)**, além de ajustar fonte da legenda, volume da música, velocidade de vídeo ou efeitos de zoom sem gastar 1 único token de rede. Inclui **Migração *Read-Through* (`v3` + `v2`) com Ranking de Completude**: avalia simultaneamente `storyboard_<v3>.json` e o legado `storyboard_<v2>.json`, contabilizando quantos `img_<sha256>.jpg` válidos (`> 2048` bytes) já existem em disco via `_calcular_hash_imagem_cena` — escolhendo o plano mais completo (ex.: resgatando `35/35` imagens `v2` mesmo que uma execução `v3` abortada tenha gravado `1/35`) e promovendo-o atomicamente (*Self-Healing*) para `v3` + `storyboard_latest`. Além disso, todos os arquivos `storyboard_*.json` persistem `"narrations"`, e `_coletar_prev_entries_cache()` realiza **Memoização de Granularidade Fina para Edições Parciais de Roteiro**: se o usuário editar apenas 1 frase de um bloco de 39 cenas (alterando `full_script` e `script_base_hash`), o motor varre todos os `storyboard_*.json` anteriores da pasta filtrados apenas às entradas com `img_<hash>.jpg` válido em disco (ranqueados por `(ok_cnt, mtime)` decrescente) e casa cada fala individualmente via igualdade exata normalizada ou limiar duplo **`difflib.SequenceMatcher >= 0.86` + `Jaccard >= 0.72`**, resgatando `visual_prompt`, `character_ids`, `reroll` e `model_override` das `N-1` frases inalteradas a **$0.00** enquanto regenera exclusivamente a frase modificada!
2. **Nível 2 (`img_<sha256>.jpg`):** indexado individualmente por `SHA-256(model_tier + aspect_ratio + prompt_cena + sha256_apenas_dos_personagens_da_cena)`. Se você trocar a foto de referência apenas do personagem `Marcos [P2]`, todas as cenas de paisagem e todas as cenas onde aparece apenas `Elena [P1]` dão **CACHE HIT instantâneo a $0.00**, regenerando na API exclusivamente as cenas em que `Marcos [P2]` atua!

---

## 6. Protocolo de Integração com a Timeline (`ai_scenes_map.txt`) e *Data Flywheel*

Ao concluir a geração, `gerar_imagens_core.pyx` grava `temp_block_N/ai_scenes_map.txt` (UTF-8 sem BOM, floats em locale `"C"`):
```text
0|0.0000|4.2800|scene_000.jpg|Elena [P1]
1|4.2800|8.9500|scene_001.jpg|Elena [P1], Marcos [P2]
2|8.9500|12.4000|scene_002.jpg|
```
* **Vínculo Determinístico 1:1:** O [TimelineBuilder.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TimelineBuilder.cpp) lê `ai_scenes_map.txt` via `loadGeneratedAiScenes()` e vincula cada arquivo diretamente ao seu slot planejado (ou aos turnos pares no Modo Híbrido `Fotos + Vídeos`), conforme documentado em [Arquitetura_indexacao_selecao_midia_timeline.md](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/docs/arquitetura/Arquitetura_indexacao_selecao_midia_timeline.md).
* **Retroalimentação do Acervo Local (*Data Flywheel*):** Quando `Acervo Local (Opcional)` (`config.aiExportDir`) está preenchido, cada cena gerada é copiada atomicamente como `ia_<slug>_<hash8>.jpg` para aquela pasta e, imediatamente após o fechamento do vídeo final ([seletor_impl.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/seletor_impl.cpp)), um `BackgroundIndexJob` aciona o `BackgroundTagger` (`BELOW_NORMAL_PRIORITY_CLASS`) para vetorizá-la no **SigLIP 2** (`.media_vectors.npz`) sem competir por CPU durante a codificação FFmpeg.

---

## 7. Mapeamento dos Arquivos do Subsistema

* **[Models.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h) & [TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp):** Estrutura `CharacterRef`, campos `aiImageModel`, `qtdImg`, `characterRefs`, `aiExportDir`, codificação `CharacterRefsB64` e migração retrocompatível de `.ini` legados.
* **[PanelFonte.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.h) & [PanelFonte.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp):** Seletor `choiceOrigemImagens` (`Pasta Local` vs. `Geração com IA`), seletor dos 4 modelos *Nano Banana*, controle `Limite Imagens (0=Auto)` e gerenciador visual de elenco com miniaturas `32x32` (`listCastRefs`).
* **[BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp) & [seletor_impl.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/seletor_impl.cpp):** Preservação de `ai_img_cache/`, fallback Whisper pré-storyboard, serialização RFC 8259 UTF-8 de `ai_storyboard_request.json` e agendamento pós-render do `BackgroundTagger` sobre `aiExportDir`.
* **[TimelineBuilder.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TimelineBuilder.h) & [TimelineBuilder.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TimelineBuilder.cpp):** Planejador unificado SSOT (`planBlockSlots()`), agrupador de teto de custo (`mergeNarrationSlotsToMax()`) e leitor `loadGeneratedAiScenes()` para vínculo determinístico 1:1 (100% Fotos IA e Modo Híbrido).
* **[gerar_imagens.py](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_imagens.py) & [gerar_imagens_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_imagens_core.pyx):** Núcleo compilado Cython de dois estágios (*Storyboard Director* + *Strict Nano Banana Synthesis*), correção EXIF, cache SHA-256 em 2 níveis, exportador de Acervo Local e autoteste offline `--self-test`.
