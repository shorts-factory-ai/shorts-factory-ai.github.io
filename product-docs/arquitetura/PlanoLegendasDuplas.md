# Plano de Implementação: Legendas Duplas (Dual Subtitles) via YouTube (yt-dlp)

Este documento descreve a especificação técnica e o plano passo a passo para permitir a exibição de **duas legendas simultâneas** na tela (uma acima da outra, estilo bilíngue), extraindo todas as legendas disponíveis no YouTube via `yt-dlp` e selecionando os idiomas escolhidos pelo usuário.

> [!IMPORTANT]
> **Diretriz de Preservação:** Nenhuma variável ou fluxo já consolidado será renomeado. A legenda primária continuará utilizando os campos existentes (`config.idioma`, `m_temLegenda`, `m_nomeLegenda`, etc.). Todas as adições para a segunda legenda serão feitas estritamente através de **novas variáveis complementares**.

---

## 1. Visão Geral da Arquitetura

```mermaid
graph TD
    UI[PanelGeral.cpp<br>Idioma Primário: config.idioma<br>Idioma Secundário: config.idiomaSecundario] 
    --> Enhancer[ContentEnhancer.cpp]

    Enhancer --> YTDLP[yt-dlp --write-subs --write-auto-subs --sub-langs 'all']
    
    YTDLP --> TempFiles[Varredura de legenda_temp.*.srt]
    
    TempFiles --> Match1[Filtro 1: config.idioma] --> Out1[legenda.srt<br>m_temLegenda = true]
    TempFiles --> Match2[Filtro 2: config.idiomaSecundario] --> Out2[legenda_sec.srt<br>m_temLegendaSecundaria = true]
    
    Out1 --> Timeline[TimelineBuilder<br>Master Clock de Cortes]
    
    Out1 --> Delay1[Delay Intro Primária]
    Out2 --> Delay2[Delay Intro Secundária]
    
    Delay1 --> Graph[FilterGraph FFmpeg]
    Delay2 --> Graph
    
    Graph --> Chaining["1. subtitles=legenda.srt (MarginV Superior)<br>2. subtitles=legenda_sec.srt (MarginV Inferior)"]
    Chaining --> OutVideo((Vídeo Final Bilíngue))
```

---

## 2. Passo a Passo de Implementação

### Passo 1: Estrutura de Dados (`Models.h` e `TemplateManager.cpp`)
**Objetivo:** Suportar as novas configurações sem quebrar nenhuma interface legada.

1. **Em [`Models.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h):**
   Adicionar à `struct BlockConfig` os seguintes novos campos:
   ```cpp
   // --- LEGENDA SECUNDÁRIA (BILÍNGUE) ---
   bool ativarLegendaDupla;            // true = queima 2 legendas se disponíveis
   std::string idiomaSecundario;       // ex: "en", "es", "pt" ou ""
   std::string corSecundariaTextoHex;  // Cor do texto da 2ª legenda (padrão: FFFFFF)
   int fontSizeSecundaria;             // Tamanho da fonte da 2ª legenda (padrão: 70)
   ```

2. **Em [`TemplateManager.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp):**
   * No método de **Salvar Template**:
     ```cpp
     store.Write("AtivarLegendaDupla", config.ativarLegendaDupla);
     store.Write("IdiomaSecundario", wxString::FromUTF8(config.idiomaSecundario));
     store.Write("CorSecundariaTexto", wxString::FromUTF8(config.corSecundariaTextoHex));
     ```
   * No método de **Carregar Template**:
     ```cpp
     config.ativarLegendaDupla = store.ReadBool("AtivarLegendaDupla", false);
     config.idiomaSecundario = store.Read("IdiomaSecundario", "").ToStdString();
     config.corSecundariaTextoHex = store.Read("CorSecundariaTexto", "FFFFFF").ToStdString();
     config.fontSizeSecundaria = store.ReadLong("FontSizeSecundaria", 70);
     ```

---

### Passo 2: Interface do Usuário (`PanelGeral.cpp`)
**Objetivo:** Permitir a escolha do segundo idioma mantendo o idioma principal intacto.

1. No construtor de [`PanelGeral.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.cpp):
   * Adicionar ao `gridGlobal` o seletor secundário logo abaixo do atual:
     ```cpp
     gridGlobal->Add(new wxStaticText(this, wxID_ANY, "Idioma Secundário (Dupla):"), 0, wxALIGN_CENTER_VERTICAL);
     wxString idiomasSec[] = { "[Desativado]", "en", "pt", "es" };
     choiceIdiomaSecundario = new wxChoice(this, wxID_ANY, wxDefaultPosition, wxDefaultSize, 4, idiomasSec);
     choiceIdiomaSecundario->SetSelection(0); // Padrão: Desativado
     gridGlobal->Add(choiceIdiomaSecundario, 1, wxEXPAND);
     ```
2. Em `PanelGeral::GetConfig(AppConfig& config)`:
   ```cpp
   wxString selSec = choiceIdiomaSecundario->GetStringSelection();
   if (selSec == "[Desativado]" || selSec.IsEmpty()) {
       config.ativarLegendaDupla = false;
       config.idiomaSecundario = "";
   } else {
       config.ativarLegendaDupla = true;
       config.idiomaSecundario = selSec.ToStdString();
   }
   ```
3. Em `PanelGeral::SetConfig(const AppConfig& config)`:
   * Restaurar a seleção do `choiceIdiomaSecundario`.

---

### Passo 3: Extração Total no YouTube com `yt-dlp` (`ContentEnhancer.cpp`)
**Objetivo:** Baixar todas as legendas disponíveis e capturar os dois idiomas solicitados.

1. **Download com `--sub-langs "all"`:**
   Na linha ~244 de [`ContentEnhancer.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.cpp#L244), alterar o comando para colher todas as faixas:
   ```cpp
   // Baixa todas as legendas nativas e automáticas disponíveis
   subCmd << "pushd \"" << appConfig.caminhoDestino << "\" && " 
          << ytdlpCmd << ffmpegLocationArg 
          << " --skip-download --write-subs --write-auto-subs --sub-langs \"all\" --sub-format srt -o \"legenda_temp\" \"" 
          << appConfig.urlYoutube << "\" && popd";
   ```

2. **Algoritmo de Filtragem e Preservação de Variáveis:**
   * A variável consolidada `melhorLegenda` continua filtrando o `appConfig.idioma` primário e gerando o `legenda.srt` (`outNomeLegenda`).
   * Adiciona-se uma nova variável `melhorLegendaSec` para o idioma secundário:
   ```cpp
   std::string melhorLegenda = "";
   std::string melhorLegendaSec = "";

   if (fs::exists(appConfig.caminhoDestino)) {
       for (const auto& entry : fs::directory_iterator(appConfig.caminhoDestino)) {
           std::string fName = entry.path().filename().string();
           if (fName.find("legenda_temp") == 0 && (fName.find(".srt") != std::string::npos || fName.find(".vtt") != std::string::npos)) {
               // 1. Filtro da Legenda Primária (Legado)
               if (fName.find("." + appConfig.idioma) != std::string::npos) {
                   melhorLegenda = fName;
               }
               // 2. Novo Filtro da Legenda Secundária
               if (appConfig.ativarLegendaDupla && !appConfig.idiomaSecundario.empty()) {
                   if (fName.find("." + appConfig.idiomaSecundario) != std::string::npos) {
                       melhorLegendaSec = fName;
                   }
               }
           }
       }
   }
   ```

3. **Geração dos Arquivos de Saída:**
   * Se `melhorLegenda` for encontrada &rarr; renomeia para `legenda.srt`, define `outTemLegenda = true`.
   * Se `melhorLegendaSec` for encontrada &rarr; renomeia para `legenda_sec.srt`, define a nova variável de saída `outTemLegendaSecundaria = true; outNomeLegendaSecundaria = "legenda_sec.srt";`.
   * **Limpeza:** Remove os arquivos `legenda_temp.*` restantes que não foram utilizados.

---

### Passo 4: Sincronização e Ajuste de Delay (`BlockProcessor.cpp`)
**Objetivo:** Manter as duas legendas rigorosamente sincronizadas com o áudio, inclusive se houver intro com delay.

1. **Novos membros em `BlockProcessor` ([`BlockProcessor.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.h)):**
   ```cpp
   bool m_temLegendaSecundaria = false;
   std::string m_nomeLegendaSecundaria = "";
   ```

2. **Propagação do Delay da Intro:**
   Em [`BlockProcessor.cpp:485`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp#L485), aplicar o mesmo deslocamento em ambos os arquivos:
   ```cpp
   if (duracaoIntro > 0.01) {
       SubtitleManager::aplicarDelay((blockPath / simpleSubName).string(), duracaoIntro);
       if (m_temLegendaSecundaria) {
           SubtitleManager::aplicarDelay((blockPath / "subs_sec.srt").string(), duracaoIntro);
       }
   }
   ```

3. **Master Clock:**
   O `m_legendasAnalise` (usado pelo `TimelineBuilder` para cortes e imagens IA) continuará sendo alimentado **exclusivamente** pelo arquivo da legenda primária (`m_nomeLegenda`), evitando qualquer conflito nos cortes de cena.

---

### Passo 5: Renderização no FFmpeg com Cálculo Anti-Colisão (`FilterGraph.cpp`)
**Objetivo:** Queimar as duas legendas em camadas sucessivas sem que uma cubra a outra.

1. **Extensão do método `addSubtitleFilter` ([`FilterGraph.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/FilterGraph.h) / [`FilterGraph.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/FilterGraph.cpp#L214)):**
   Permitir passar um parâmetro opcional `int customMarginV = -1` e customização de cor:
   ```cpp
   void FilterGraph::addSubtitleFilter(const std::string& in_label, 
                                       const std::string& out_label, 
                                       const AppConfig& config, 
                                       const std::string& sub_filename, 
                                       bool is_ass, 
                                       int customMarginV,
                                       const std::string& customColorHex,
                                       int customFontSize);
   ```

2. **Matemática do Posicionamento Vertical:**
   * **Margem Base (Legenda Secundária - Embaixo):**
     `int marginSec = (config.opcaoFormato == 2) ? 480 : 60;`
   * **Margem Deslocada (Legenda Primária - Em Cima):**
     Para que o texto de cima fique imediatamente acima da legenda secundária, calculamos a margem adicionando o tamanho da fonte inferior mais um espaçamento (*padding*):
     `int marginPri = marginSec + (config.fontSizeSecundaria * 1.4) + 15;`

3. **Encadeamento no Grafo do FFmpeg (`BlockProcessor.cpp:490`):**
   ```cpp
   if (m_temLegenda && blockConfig.gerarLegendas) {
       std::string ext = fs::path(m_nomeLegenda).extension().string();
       std::string simpleSubName = (ext == ".ass" ? "subs.ass" : "subs.srt");
       fs::copy_file(blockPath / m_nomeLegenda, blockPath / simpleSubName, fs::copy_options::overwrite_existing);

       if (m_temLegendaSecundaria) {
           fs::copy_file(blockPath / m_nomeLegendaSecundaria, blockPath / "subs_sec.srt", fs::copy_options::overwrite_existing);
           
           // 1. Queima a Legenda Primária (Superior)
           finalGraph.addSubtitleFilter(vLabel, "[v_sub1]", blockConfig, simpleSubName, m_ehLegendaAss, marginPri, blockConfig.corPrimariaHex, blockConfig.fontSize);
           
           // 2. Queima a Legenda Secundária (Inferior)
           finalGraph.addSubtitleFilter("[v_sub1]", "[v_sub]", blockConfig, "subs_sec.srt", false, marginSec, blockConfig.corSecundariaTextoHex, blockConfig.fontSizeSecundaria);
           
           vLabel = "[v_sub]";
       } else {
           // Fluxo normal legado com 1 única legenda
           finalGraph.addSubtitleFilter(vLabel, "[v_sub]", blockConfig, simpleSubName, m_ehLegendaAss);
           vLabel = "[v_sub]";
       }
   }
   ```

---

## 3. Comportamento de Falha (Degradação Graciosa)

* **O YouTube tem ambos os idiomas:** Ambas as legendas são queimadas na tela perfeitamente sincronizadas.
* **O YouTube só tem o idioma primário:** O `m_temLegendaSecundaria` permanece `false`. O sistema renderiza a legenda primária exatamente como faz hoje, sem erro e sem travar.
* **O YouTube não tem legendas:** O sistema ativa o fallback do Whisper já existente para o idioma primário.

---

## 4. Resumo das Alterações por Arquivo

| Arquivo | O que muda | Risco de quebra |
|---|---|---|
| [`Models.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h) | Adiciona 4 novos campos no final de `BlockConfig` | Zero (Não altera campos existentes) |
| [`TemplateManager.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp) | Adiciona leitura/escrita dos 4 campos | Zero |
| [`PanelGeral.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.cpp) | Adiciona `choiceIdiomaSecundario` na grade de opções | Zero |
| [`ContentEnhancer.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.cpp) | `--sub-langs "all"` no yt-dlp + laço de captura da 2ª legenda | Baixo |
| [`BlockProcessor.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp) | Aplicação de delay duplo e chamada em cadeia no FilterGraph | Baixo |
| [`FilterGraph.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/FilterGraph.cpp) | Suporte a parâmetros opcionais de `MarginV` e tamanho no filtro | Zero (Mantém compatibilidade com chamada antiga) |
