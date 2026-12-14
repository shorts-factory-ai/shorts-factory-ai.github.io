# 🎬 Plano de Execução: Implementação de Exportação em Múltiplas Resoluções (HD, Full HD e 4K)

Este documento apresenta o planejamento arquitetural e de engenharia para introduzir a seleção dinâmica de resolução de saída no **Seletor de Conteúdo**, abrangendo desde **HD (720p)**, passando pelo padrão **Full HD (1080p)**, até o **4K Ultra HD (2160p)**.

---

## 1. Visão Geral e Objetivos

Atualmente, o sistema possui a seleção de **Formato de Tela** (`opcaoFormato` no [PanelGeral.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.cpp)):
* Horizontal (16:9)
* Vertical (9:16)
* Quadrado (1:1)

No entanto, as dimensões em pixels estão fixadas em **Full HD** (`1080x1920`, `1920x1080` e `1080x1080`) hardcoded em múltiplos pontos do pipeline de C++.

### O Objetivo:
Criar o campo de configuração **Resolução de Saída** (`opcaoResolucao`), desacoplando a proporção de aspecto da densidade de pixels e permitindo que o usuário escolha a fidelidade visual do vídeo final.

---

## 2. Matriz de Resoluções do Sistema (3x3)

A combinação entre a **Proporção** (`opcaoFormato`) e a **Qualidade** (`opcaoResolucao`) define a geometria exata do canvas:

| Proporção (`opcaoFormato`) | Baixa (HD - 720p) <br> `opcaoResolucao = 1` | Média (Full HD - 1080p) *(Padrão)* <br> `opcaoResolucao = 0` | Alta (4K - 2160p) <br> `opcaoResolucao = 2` |
| :--- | :---: | :---: | :---: |
| **Horizontal (16:9 - YouTube)** | `1280 x 720` | `1920 x 1080` | `3840 x 2160` |
| **Vertical (9:16 - TikTok/Shorts)** | `720 x 1280` | `1080 x 1920` | `2160 x 3840` |
| **Quadrado (1:1 - Feed Instagram)** | `720 x 720` | `1080 x 1080` | `2160 x 2160` |

> [!NOTE]
> Adotamos a convenção onde `opcaoResolucao = 0` é Full HD (1080p) para manter 100% de retrocompatibilidade com perfis e configurações já salvos de versões anteriores.

---

## 3. Diagrama de Fluxo e Propagação

```mermaid
flowchart TD
    UI["PanelGeral (wxChoice: Resolução)"] --> Config["AppConfig.opcaoResolucao"]
    Config --> Propagate["gui_main.cpp (Propaga para BlockConfig)"]
    
    Propagate --> UtilsCalc["Utils::GetTargetResolution(formato, resolucao)"]
    
    UtilsCalc --> Timeline["TimelineBuilder.cpp<br>(Corte FFmpeg de Clipes na Resolução Alvo)"]
    UtilsCalc --> Filter["FilterGraph.cpp<br>(Canvas w_base, h_base e Escala de Overlays)"]
    UtilsCalc --> Block["BlockProcessor.cpp<br>(Intro de Texto e Margens das Legendas)"]
    UtilsCalc --> Pip["PipManager.cpp<br>(Avatar PiP Proporcional)"]
    UtilsCalc --> Python["ContentEnhancer / Whisper<br>(PlayResX e PlayResY para Legendas ASS)"]
    
    Timeline --> FFmpegFinal["Render Final FFmpeg (video_final.mp4)"]
    Filter --> FFmpegFinal
    Block --> FFmpegFinal
```

---

## 4. O Desafio Crítico: Escala Proporcional Responsiva (Scale Factor)

> [!WARNING]
> Em vídeos 4K (`2160x3840`), a quantidade de pixels é **4 vezes maior** que no Full HD (`1080x1920`). Se mantivermos valores fixos em pixels, uma legenda com tamanho de fonte `40px` ou um avatar PiP de `350px` parecerão miniaturas na tela.

### Solução Matemática:
Definir um **Fator de Escala Normalizado** baseado na altura base de referência (1080p vertical = 1920px):

$$\text{scaleFactor} = \frac{\text{targetHeight}}{1920.0}$$

* **HD (720p):** $\text{scaleFactor} = \frac{1280}{1920} \approx 0.667\times$
* **Full HD (1080p):** $\text{scaleFactor} = \frac{1920}{1920} = 1.0\times$
* **4K (2160p):** $\text{scaleFactor} = \frac{3840}{1920} = 2.0\times$

### Elementos que utilizarão o `scaleFactor`:
1. **Tamanho da Fonte das Legendas:** `fontSizeFinal = config.fontSize * scaleFactor`
2. **Espessura de Borda e Sombra:** `borderFinal = config.borderSize * scaleFactor`, `shadowFinal = config.shadowSize * scaleFactor`
3. **Margem Vertical das Legendas:** `marginVFinal = marginVBase * scaleFactor`
4. **Espaço entre Legendas Duplas:** `distancia = 15 * scaleFactor`
5. **Avatar PiP (Anime/Webcam):** `pipSizeFinal = 350 * scaleFactor` (700px em 4K)
6. **Emojis Dinâmicos:** Dimensões dos stickers redimensionadas proporcionalmente.

---

## 5. Mapeamento Completo de Arquivos e Alterações

### 📁 Camada 1: Modelos e Estruturas de Dados
* [Models.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h):
  * Adicionar `int opcaoResolucao; // 0=1080p (Full HD), 1=720p (HD), 2=2160p (4K)` em `AppConfig`.
  * Adicionar `int opcaoResolucao;` em `BlockConfig`.

### 📁 Camada 2: Centralização de Resolução
* [Utils.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Utils.h) e [Utils.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Utils.cpp):
  * Criar `void Utils::GetTargetResolution(int formato, int resolucao, int& outW, int& outH);`
  * Criar `std::string Utils::GetTargetResolutionStr(int formato, int resolucao, char sep = ':');`
  * Criar `double Utils::GetResolutionScaleFactor(int formato, int resolucao);`
  * **Benefício:** Elimina dezenas de linhas duplicadas de `(opcaoFormato == 1) ? 1920 : 1080` espalhadas pelo projeto.

### 📁 Camada 3: Interface Gráfica e Persistência
* [PanelGeral.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.h) e [PanelGeral.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.cpp):
  * Adicionar controle `wxChoice* choiceResolucao`.
  * Opções:
    1. `"Full HD (1080p) - Recomendado"`
    2. `"HD (720p) - Renderização Rápida"`
    3. `"4K Ultra HD (2160p) - Máxima Fidelidade"`
  * Mapear em `GetConfig()` e `SetConfig()`.
* [TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp):
  * Salvar e restaurar a chave `"Resolucao"` no arquivo de template/perfil.
* [gui_main.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp):
  * Propagar `bc.opcaoResolucao = globalConfig.opcaoResolucao` para todos os blocos no método `GetProjectConfig()`.

### 📁 Camada 4: Fatiamento de Clipes
* [TimelineBuilder.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TimelineBuilder.cpp):
  * Atualizar as chamadas do FFmpeg nos métodos `build()` (linha 328) e `processIntro()` (linha 419) para usar as dimensões retornadas por `Utils::GetTargetResolutionStr(appConfig.opcaoFormato, appConfig.opcaoResolucao)`.

### 📁 Camada 5: Graph de Filtros e Composição de Vídeo (Concluída - Commit `5e556f8`)
* [FilterGraph.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/FilterGraph.cpp):
  * Substituído `w_base = 1080` e `h_base = 1920` em `addVideoSource` pelas dimensões calculadas dinamicamente com `getTargetResolution`.
  * Filtro de fundo desfocado (`boxblur`) escalonado proporcionalmente pelo `scaleFactor` (`std::round(40 * scaleFactor)`).
  * Camada de emojis com dimensionamento de fonte dinâmico responsivo (`scaledEmojiSize`).
  * `addSubtitleFilter` atualizado com escalonamento responsivo de `fSize`, `borderSize`, `shadowSize` e `marginV` para legendas `.srt`.
  * `addWatermarkFilter` atualizado com margens e sombras escalonadas responsivamente.

### 📁 Camada 6: Processamento de Blocos (Concluída - Commit `7e795ad`)
* [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp):
  * Atualizada a geração da intro de texto (linha 70) para a resolução alvo via `getTargetResolutionStr(..., 'x')` e `introFontSize` escalonado.
  * Corrigidas as margens das legendas primária e secundária (linhas 509-510) utilizando `h_base` dinâmico em vez de `1920` e empilhamento proporcional.
  * Escalonado o tamanho do avatar (`avatarSize`) e respiro das bordas (`padding`) com `scaleFactor`.

### 📁 Camada 7: Picture-in-Picture (Avatar) (Concluída - Commit `bf357ee`)
* [PipManager.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PipManager.h) e [PipManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PipManager.cpp):
  * Implementado `PipManager::getPipSize(const AppConfig& config)` escalonando o diâmetro do avatar por `scaleFactor` como Single Source of Truth (SSOT).
  * `generatePipFilters` consome `getPipSize(config)` para corte, escala e máscara alpha `geq`.
  * [`BlockProcessor.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp) sincronizado consumindo `PipManager::getPipSize(blockConfig)`.

### 📁 Camada 8: Marca d'Água (Concluída e Polida - Commit `bfede9f`)
* [WatermarkManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/WatermarkManager.cpp):
  * **Imagem:** Utiliza `scale2ref=w=rw*scalePct:h=-1`, onde `rw` (*reference width*) é a largura dinâmica do vídeo de fundo (2160px em 4K). A marca d'água de imagem dobra de tamanho automaticamente preservando o percentual configurado pelo usuário.
  * **Texto:** O tamanho da fonte é dinâmico (`fontsize=h*0.01` = 1% da altura real). As margens de deslocamento e sombras foram aprimoradas com `scaleFactor` (`marginOffset` e `shadowOffset` proporcionais à resolução).
  * O posicionamento utiliza macros internas do FFmpeg (`main_w-overlay_w`, `main_h-overlay_h`), que se recalculam automaticamente para qualquer dimensão de tela.

### 📁 Camada 9: Legendas Automáticas e Karaokê (Consolidada)
* [gerar_karaoke_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_karaoke_core.pyx), [transcrever_audio_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/transcrever_audio_core.pyx) e [ContentEnhancer.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.cpp):
  * **Consolidada com Canvas Canônico de Referência (Virtual Design Canvas):**
  * O C++ transmite o canvas canônico (`1080x1920`, `1920x1080`, `1080x1080`) nos cabeçalhos `PlayResX` e `PlayResY`.
  * Na renderização do FFmpeg (`subtitles=legenda.ass`), o motor do `libass` projeta as curvas de Bézier vetoriais das fontes diretamente na resolução final de saída (720p, 1080p ou 4K), com fidelidade máxima e zero perda de nitidez.
  * Legendas SRT não-ASS têm estilo escalonado diretamente pelo C++ no [FilterGraph.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/FilterGraph.cpp).

---

## 6. Fases de Execução Passo a Passo

```mermaid
gantt
    title Cronograma de Implementação
    dateFormat  X
    axisFormat  Fase %s
    section Core & Dados
    Fase 1 - Modelos & Utils Centralizador    :active, 0, 1
    section Interface
    Fase 2 - PanelGeral & TemplateManager     :1, 2
    section Processamento
    Fase 3 - TimelineBuilder Clipes           :2, 3
    Fase 4 - FilterGraph & Canvas             :3, 4
    Fase 5 - BlockProcessor & Legendas        :4, 5
    Fase 6 - PipManager & Whisper Args        :5, 6
    section Validação
    Fase 7 - Testes de Render e Validação 4K  :6, 7
```

* **Passo 1 [Concluído]:** Declarar os campos em `Models.h` e criar os métodos utilitários em `Utils.h`/`Utils.cpp`.
* **Passo 2 [Concluído]:** Adicionar o seletor `choiceResolucao` na interface do `PanelGeral` e integrar com `TemplateManager` e `gui_main.cpp`.
* **Passo 3 [Concluído]:** Adaptar `TimelineBuilder.cpp` para cortar os clipes já na resolução correta.
* **Passo 4 [Próximo]:** Adaptar `FilterGraph.cpp` para suportar o canvas dinâmico e o fator de escala.
* **Passo 5:** Adaptar `BlockProcessor.cpp` para intro e legendas proporcionais.
* **Passo 6:** Adaptar `PipManager.cpp` e argumentos de chamada do Python/Whisper.
* **Passo 7:** Compilação de teste local e geração de um clipe piloto em 4K para validar proporções e estabilidade.

---

## 7. Análise de Performance e Recomendações Técnicas para 4K

> [!TIP]
> **Codificação em 4K:**
> * Resolução 4K possui 8.294.400 pixels por frame (contra 2.073.600 do Full HD).
> * O preset atual do FFmpeg (`-preset ultrafast`) mantém a renderização viável mesmo em CPUs intermediárias.
> * O consumo de memória RAM do FFmpeg para buffer de frames 4K durante transições `xfade` aumentará de ~400MB para cerca de 1.2GB a 1.8GB, o que é seguro para qualquer máquina moderna de edição de vídeo (8GB+ RAM).
> * Bitrate: O FFmpeg ajustará o bitrate de vídeo automaticamente via CRF padrão para manter a fidelidade em 4K sem estourar o tamanho do arquivo.
