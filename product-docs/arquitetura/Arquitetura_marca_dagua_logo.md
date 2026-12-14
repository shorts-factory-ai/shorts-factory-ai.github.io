# 🏷️ Arquitetura Técnica: Marca D'água Bimodal (Logo RGBA / Texto Dinâmico), Remoção de Fundo IA (U²-Net) e Composição Responsiva via FFmpeg

Este documento descreve a arquitetura ponta a ponta do subsistema de **Proteção Autoral e Identidade Visual (Marca D'água / Logotipo)** do **Shorts Factory AI / Seletor de Conteúdo** (`appConfig.marcaDagua == true`), cobrindo a interface bimodal e o histórico visual MRU em `wxWidgets` ([PanelVideo.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelVideo.cpp)), o contrato de estado e persistência ([Models.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h), [TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp)), o gerenciador de cache e projeção matemática em C++17 ([WatermarkManager.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/WatermarkManager.h), [WatermarkManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/WatermarkManager.cpp)), o pré-processador neural compilado em Cython ([process_watermark_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/process_watermark_core.pyx)) e o empilhamento de camadas (*Z-Order*) na renderização final ([BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp)).

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Interface Bimodal Exclusiva** | **`wxRadioBox` (`Texto` vs. `Imagem`) com alternância dinâmica (`Show`/`Hide`)** | Mantém o painel enxuto em [PanelVideo.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelVideo.cpp), exibindo apenas os controles pertinentes ao modo selecionado e oferecendo pré-visualização proporcional (`150×100`) sobre o fundo do tema para inspeção imediata de transparência. |
| **Histórico Visual de Logos (*MRU*)** | **`wxBitmapComboBox` (`24×24`) + Persistência em `watermark_history.txt`** | Armazena até os **10 logotipos mais recentes** em ordem *Most Recently Used* (movendo o último utilizado para o índice `0`), permitindo alternar identidades visuais de múltiplos canais em 1 clique. |
| **Recorte Neural de Fundo (*Opcional*)** | **`rembg` (`U²-Net` em ONNX Runtime) via `process_watermark_core.pyx`** | Permite ao usuário selecionar logos em `.jpg` ou `.png` com fundo sólido (branco/preto) e extrair automaticamente a máscara saliente para um PNG de 4 canais (`BGRA` / `RGBA`), com *self-healing* de dependências e *fallback* gracioso para a imagem original. |
| **Cache Global Entre Projetos** | **Diretório Persistente `watermarks_cache/<stem>_<hash>[_nobg].png`** | Diferente dos caches temporários por bloco, o recorte de fundo da logo é gravado na raiz do aplicativo com hash combinando `caminho + file_size + last_write_time`, reaproveitando o PNG transparente em **0ms** entre projetos e invalidando automaticamente caso a arte seja editada no disco. |
| **Pré-Visualização Fiel (*WYSIWYG Probe*)** | **Botão `Gerar Preview da Marca D'água` ➔ `OnPreviewWatermark()` (`-frames:v 1`)** | Lê em tempo real o Formato (`9:16` / `16:9` / `1:1`) e a Resolução (`720p` / `1080p` / `4K`) do `PanelGeral`, escolhe uma foto real do bloco (ou quadro neutro `#2b303b`) e invoca o próprio `WatermarkManager` para exibir a prévia exata (~150 ms) no *Player de Mídia*. |
| **Injeção Desacoplada no Grafo** | **Filtro Fonte `movie='...'[wm_src]` dentro do `filter_complex`** | Carrega o logotipo diretamente dentro do grafo de filtros, sem adicionar novas entradas `-i` no `FFmpegBuilder` e sem deslocar os índices numéricos de mapeamento do áudio master (`N:a:0`) ou da aura do avatar. |
| **Escalonamento Independente de Resolução** | **Filtro Dual-Input `scale2ref=w=rw*<pct>:h=-1`** | Dimensiona a largura da logo como fração exata (`1%..100%`, padrão `15%`) da largura real do vídeo de referência (`rw`) com altura proporcional automática (`h=-1`), mantendo identidade visual idêntica em exportações `720p`, `1080p` ou `4K` (`9:16`, `16:9` e `1:1`). |
| **Controle Puro de Opacidade Alpha** | **`format=rgba,colorchannelmixer=aa=<0.0..1.0>`** | Multiplica exclusivamente o coeficiente alfa (`aa`) sem alterar os canais cromáticos RGB, preservando o *anti-aliasing* suave das bordas recortadas da logo. |
| **Trajetória Anti-Remoção (Modo Texto)** | **Curva Paramétrica de Lissajous (`sin(0.45t)` × `cos(0.35t)`)** | Quando `Movimento Aleatório` está ativo no modo Texto, desloca a assinatura continuamente por toda a área segura da tela em frequências angulares não-múltiplas (`9:7`), impedindo remoção por *crop* ou *blur* estático. |
| **Sincronismo Pós-Intro & Topo Absoluto (*Z-Order*)** | **Gate `:enable='gte(t, duracaoIntro)'` + Último Nó `[v_out]`** | Oculta a marca durante a vinheta de abertura (`Intro`) e posiciona o `overlay`/`drawtext` no último estágio do [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp#L711-L720), garantindo que nem clipes, nem legendas, nem o PiP/Avatar encubram a marca do canal. |

---

## 2. Diagrama de Fluxo Ponta a Ponta

```mermaid
flowchart TD
    subgraph UI_LAYER["1. Interface e Persistencia (PanelVideo.cpp & TemplateManager.cpp)"]
        PV["Grupo Marca D'agua (PanelVideo)\n• Ativar Marca D'agua (chkMarcaDagua)\n• Tipo: Texto (txtMarcaDagua + chkMarcaMovimento)\n• Tipo: Imagem (Historico MRU 10 itens + Preview 150x100)\n• Remover Fundo IA + Opacidade (0..100%) + Tamanho (1..100%) + Posicao (0..4)"]
        HIST["watermark_history.txt\n• Top 10 logos recentes (MRU)\n• Miniaturas 24x24 no wxBitmapComboBox"]
        TM["TemplateManager\n• Salva MarcaDagua, TextoMarca, MarcaMovimento\n• Salva WmIsImage, WmPath, WmRemoveBg, WmOpacity, WmPosition, WmSize"]
        PV --> HIST
        PV --> TM
    end

    subgraph PREP_CACHE["2. Pre-Processamento e Cache Global (WatermarkManager.cpp & Cython)"]
        CHK_TYPE{"watermarkIsImage?"}
        C_WM{"Existe em watermarks_cache/\n<stem>_<hash>[_nobg].png?"}
        PY_BG["process_watermark.py -> process_watermark_core.pyx\n• cv2.imread(IMREAD_UNCHANGED)\n• Se remove_bg=1: rembg (U2-Net ONNX) -> RGBA 4 canais\n• Fallback seguro p/ imagem original se falhar"]
        CHK_TYPE -->|"Sim (Logo)"| C_WM
        C_WM -->|"Hit (0ms)"| GEN_IMG
        C_WM -->|"Miss"| PY_BG --> GEN_IMG
        CHK_TYPE -->|"Nao (Texto)"| GEN_TXT
    end

    subgraph FF_FILTER["3. Projecao Matematica no Grafo FFmpeg (WatermarkManager::generateFilter)"]
        GEN_IMG["Sub-Grafo de Imagem (RGBA)\n1. movie='path'[wm_src]\n2. format=rgba,colorchannelmixer=aa=opacidade[wm_op]\n3. [wm_op][v_in]scale2ref=w=rw*pct:h=-1[wm_ready][v_ref]\n4. [v_ref][wm_ready]overlay=x=xPos:y=yPos:enable='gte(t,tIntro)'[v_out]"]
        GEN_TXT["Sub-Grafo de Texto (drawtext)\n• Fixo (Inf. Dir. c/ margem escalonada)\n• Ou Curva de Lissajous: sin(0.45t) x cos(0.35t)\n• enable='gte(t,tIntro)' -> [v_out]"]
    end

    subgraph Z_STACK["4. Empilhamento Z-Order Final (BlockProcessor.cpp)"]
        STACK["Ordem de Pintura (Fundo -> Topo):\n1. Clipes / Parallax 3D / Blur Background\n2. Legendas (.srt / Karaoke .ass)\n3. Aura Animada + Avatar Anime / PiP Narrador\n4. Marca D'agua / Logo -> [v_out] (Topo Absoluto)"]
        GEN_IMG --> STACK
        GEN_TXT --> STACK
    end

    TM --> CHK_TYPE
```

---

## 3. Formulação Matemática e Engenharia dos Filtros FFmpeg

### 3.1. Gate Temporal de Abertura (`watermarkStartTime`)
No [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp#L712-L719), antes de construir o filtro, o sistema vincula `blockConfig.watermarkStartTime = duracaoIntro`. Quando `watermarkStartTime > 0.1`, `WatermarkManager::generateFilter()` acopla a expressão booleana:

```text
:enable='gte(t, watermarkStartTime)'
```

Enquanto $t < t_{\text{intro}}$, o FFmpeg faz *bypass* da renderização da marca com custo zero de composição, exibindo a vinheta limpa e ativando a marca exatamente no primeiro quadro do conteúdo principal.

### 3.2. Projeção Responsiva de Logotipo (`watermarkIsImage == true`)
Para que um mesmo template funcione sem distorção tanto em Shorts verticais (`1080×1920`) quanto em vídeos horizontais `4K` (`3840×2160`), a cadeia evita dimensões fixas em pixels:

1. **Sanitização de Sintaxe do Filtro `movie=`:** Converte separadores Windows `\` para `/` e escapa dois-pontos de unidade de disco (`C:` ➔ `C\:`), prevenindo conflito com o delimitador `:` do parser de parâmetros do `libavfilter`.
2. **Modulação Linear de Transparência:** Dado $O \in [0.0, 1.0]$ (`slider / 100.0f`), aplica `format=rgba,colorchannelmixer=aa=O`, onde o canal de saída alfa torna-se $A'(x,y) = O \cdot A(x,y)$.
3. **Proporcionalidade via `scale2ref`:** Sendo $S = \frac{\text{watermarkSize}}{100.0}$ (padrão `0.15`), o filtro `[wm_op][v_in]scale2ref=w=rw*S:h=-1[wm_ready][v_ref]` define:
   $$W_{\text{logo}} = S \cdot W_{\text{vídeo}}, \qquad H_{\text{logo}} = W_{\text{logo}} \cdot \frac{h_{\text{orig}}}{w_{\text{orig}}}$$
4. **Matriz das 5 Âncoras Espaciais (`overlay`):**
   | Código (`watermarkPosition`) | Posição na UI | Expressão `x` | Expressão `y` |
   | :---: | :--- | :--- | :--- |
   | **`0`** | Canto Sup. Esq. | `0` | `0` |
   | **`1`** | Canto Sup. Dir. | `main_w-overlay_w` | `0` |
   | **`2`** | Canto Inf. Esq. | `0` | `main_h-overlay_h` |
   | **`3` *(Padrão)*** | Canto Inf. Dir. | `main_w-overlay_w` | `main_h-overlay_h` |
   | **`4`** | Centro | `(main_w-overlay_w)/2` | `(main_h-overlay_h)/2` |

### 3.3. Projeção Dinâmica de Texto (`watermarkIsImage == false`)
No modo textual, o filtro `drawtext` utiliza fonte proporcional à altura do quadro (`fontsize=h*0.01`), preenchimento `white@0.9` e sombra projetada `black@0.6` escalonada por `getResolutionScaleFactor()`:

* **Posição Estática (`marcaMovimento == false`):** Ancorado no canto inferior direito com recuo adaptativo `marginOffset = max(10, round(40 * scaleFactor))`:
  $$x = W - w_t - \text{marginOffset}, \qquad y = H - h_t - \text{marginOffset}$$
* **Trajetória Harmônica Anti-Pirataria (`marcaMovimento == true`):** Descreve uma **Curva de Lissajous** contínua centrada no quadro:
  $$x(t) = \frac{W - w_t}{2} + \frac{W - w_t}{2.2}\sin(0.45t), \qquad y(t) = \frac{H - h_t}{2} + \frac{H - h_t}{2.2}\cos(0.35t)$$
  O denominador `2.2` ($> 2.0$) reserva automaticamente uma margem de segurança de $\approx 4{,}5\%$ em todas as bordas, garantindo que o texto jamais seja truncado para fora do quadro em nenhuma fase da oscilação.

---

## 4. Contrato de Persistência e Mapeamento de Arquivos

### 4.1. Chaves Persistidas em `templates.ini` e `autosave_sessao.ini` ([TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp#L180-L188))

| Chave `.ini` | Campo em `BlockConfig` / `AppConfig` | Tipo / Padrão | Descrição |
| :--- | :--- | :---: | :--- |
| `MarcaDagua` | `marcaDagua` | `bool` (`false`) | Chave geral que habilita a inserção da marca no bloco. |
| `TextoMarca` | `textoMarcaDagua` | `string` (`"Seu Nome"`) | Conteúdo exibido quando o modo Texto está selecionado. |
| `MarcaMovimento` | `marcaMovimento` | `bool` (`true`) | Ativa a trajetória de Lissajous no modo Texto. |
| `WmIsImage` | `watermarkIsImage` | `bool` (`false`) | `false` = Texto (`drawtext`), `true` = Imagem/Logo (`overlay`). |
| `WmPath` | `watermarkImagePath` | `string` (`""`) | Caminho UTF-8 do arquivo `.png` / `.jpg` da logo. |
| `WmRemoveBg` | `watermarkRemoveBg` | `bool` (`false`) | Aciona recorte neural `rembg` (U²-Net) no pré-processamento. |
| `WmOpacity` | `watermarkOpacity` | `float` (`0.80`) | Multiplicador do canal Alpha (`0.0` transparente a `1.0` opaco). |
| `WmPosition` | `watermarkPosition` | `int` (`3`) | Âncora geométrica (`0`=TL, `1`=TR, `2`=BL, `3`=BR, `4`=Centro). |
| `WmSize` | `watermarkSize` | `int` (`15`) | Largura percentual da logo em relação à largura do vídeo (`1..100%`). |

### 4.2. Mapeamento dos Arquivos do Subsistema

* **[Models.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h#L83-L93) & [TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp#L180-L188):** Definição dos campos de estado por bloco e serialização UTF-8 em templates e sessão automática.
* **[PanelVideo.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelVideo.h) & [PanelVideo.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelVideo.cpp#L99-L190):** Controles visuais retráteis, pré-visualização `150×100` e gestão do histórico MRU (`watermark_history.txt`).
* **[WatermarkManager.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/WatermarkManager.h) & [WatermarkManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/WatermarkManager.cpp):** Orquestração do cache global `watermarks_cache/`, chamada segura ao Python e geração das cadeias `movie`/`colorchannelmixer`/`scale2ref`/`overlay` e `drawtext`.
* **[process_watermark.py](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/process_watermark.py) & [process_watermark_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/process_watermark_core.pyx):** Módulo Cython de remoção de fundo via `rembg` (ONNX Runtime) com exportação BGRA de 4 canais.
* **[BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp#L711-L720):** Sincronização `watermarkStartTime = duracaoIntro` e acoplamento no topo absoluto do grafo de vídeo (`[v_out]`).
