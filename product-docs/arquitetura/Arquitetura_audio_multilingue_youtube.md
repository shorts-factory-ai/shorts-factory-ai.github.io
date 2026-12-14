# Plano de Implementação: Áudio Multilíngue com Limpeza de Voz IA (Demucs / BS-RoFormer) via YouTube

Este documento especifica a arquitetura técnica, o fluxo de dados e as alterações passo a passo no Seletor para:
1. Permitir a seleção **granular e independente** dos idiomas de áudio adicionais (`Inglês` e/ou `Espanhol`).
2. **Garantir o download da melhor faixa absoluta de áudio do YouTube:** Prioridade máxima para a faixa **`251` (Opus, 48.000 Hz)**, com fallback para a **`140` (AAC-LC)**.
3. **Aplicar a limpeza e isolamento de voz por IA (Demucs / BS-RoFormer)** em cada faixa selecionada, removendo músicas antigas e ruídos ruins da dublagem do YouTube.
4. Submeter cada faixa limpa ao **AudioProcessor**, aplicando o alinhamento de intro (`adelay`), a nova trilha musical (`layer_music.wav`) com sidechain ducking e os efeitos sonoros (SFX).
5. Gerar na pasta do bloco os arquivos `audio_master_en.mp3` e `audio_master_es.mp3` (e concatenar no stitching final para `audio_final_en.mp3` e `audio_final_es.mp3`).

---

## 1. Análise Comparativa das Duas Melhores Faixas e Escolha Determinística

Com base na sondagem real do canal do YouTube:

| ID | Container | Codec | Taxa de Amostragem | Bitrate | Ordem de Prioridade | Motivo Técnico |
|---|---|---|---|---|---|---|
| **`251`** (`251-0` EN / `251-1` ES) | **webm** | **Opus** | **48.000 Hz (48 kHz)** | ~103-110 kbps | **1ª Escolha (Alvo Principal)** | Frequência de 48 kHz nativa do projeto (`-ar 48000`), sem artefatos metálicos em agudos (>16 kHz), ideal para isolamento com Demucs / BS-RoFormer. |
| **`140`** (`140-0` EN / `140-1` ES) | m4a | AAC-LC | 44.100 Hz (44.1 kHz) | ~130 kbps | **2ª Escolha (Fallback Seguro)** | Excelente fidelidade, mas usa amostragem de CD (44.1 kHz) e codec legado. Ativado apenas se o YouTube não tiver Opus. |

### Regra do Seletor no `yt-dlp`:
```bash
ba[language^=en][acodec=opus]/ba[language^=en][protocol^=http]/ba[language^=en]
```
1. **Primeira tentativa:** Busca a faixa `bestaudio` que comece com `en` (`en-US`, `en-GB`, etc.) e tenha codec **Opus** (`251-0`).
2. **Segunda tentativa (Fallback):** Se for um vídeo legado sem Opus, pega a melhor faixa HTTPS (`140-0` AAC).
3. **Descarte automático:** Ignora faixas `low` (`139`, `249`, `250`) e transmissões `m3u8` (`233`, `234`).

---

## 2. Visão Geral do Pipeline de Tratamento de Áudio

```mermaid
flowchart TD
    subgraph Entrada [1. Download Seletivo de Alta Fidelidade]
        YT[Vídeo YouTube] -->|Se Inglês Ativo| DL_EN["audio_en.mp3 (Força Formato 251 Opus 48kHz)"]
        YT -->|Se Espanhol Ativo| DL_ES["audio_es.mp3 (Força Formato 251 Opus 48kHz)"]
        YT --> DL_PT["audio_bg.mp3 (Principal)"]
    end

    subgraph Limpeza [2. Tratamento e Isolamento de Voz IA]
        DL_PT -->|isolarVoz| DemucsPT["Demucs / BS-RoFormer -> voz_isolada.wav"]
        DL_EN -->|isolarVoz| DemucsEN["Demucs / BS-RoFormer -> voz_isolada_en.wav"]
        DL_ES -->|isolarVoz| DemucsES["Demucs / BS-RoFormer -> voz_isolada_es.wav"]
    end

    subgraph AudioEngine [3. Re-Masterização Multicamadas]
        DemucsPT --> AP_PT["AudioProcessor -> audio_master.mp3"]
        DemucsEN --> AP_EN["AudioProcessor -> audio_master_en.mp3"]
        DemucsES --> AP_ES["AudioProcessor -> audio_master_es.mp3"]

        M["Nova Música de Fundo"] -.-> AP_PT & AP_EN & AP_ES
        S["Efeitos Sonoros (SFX)"] -.-> AP_PT & AP_EN & AP_ES
        D["Delay da Intro (adelay)"] -.-> AP_PT & AP_EN & AP_ES
    end

    subgraph Entrega [4. Arquivos Prontos na Pasta do Bloco]
        AP_PT --> V["block_X_final.mp4 (com voz PT limpa + música nova)"]
        AP_EN --> OutEN["audio_master_en.mp3 (Voz EN limpa + música nova + SFX)"]
        AP_ES --> OutES["audio_master_es.mp3 (Voz ES limpa + música nova + SFX)"]
    end
```

---

## 3. Tabela de Isomorfismo e Paridade Absoluta das 3 Faixas

Cada uma das 10 etapas é aplicada de forma **rigorosamente idêntica** para Português, Inglês e Espanhol:

| # | Etapa do Processamento | Trilha 1: Português (Principal) | Trilha 2: Inglês (Secundária) | Trilha 3: Espanhol (Secundária) | Paridade |
|---|---|---|---|---|:---:|
| **1** | **Download de Alta Fidelidade** | Prioriza Opus 48kHz (`251-2`) / AAC (`140-2`) | Prioriza Opus 48kHz (`251-0`) / AAC (`140-0`) | Prioriza Opus 48kHz (`251-1`) / AAC (`140-1`) | **100% Idêntico** |
| **2** | **Limpeza com IA (Demucs / BS-RoFormer)** | Remove instrumental &rarr; `voz_isolada.wav` | Remove instrumental &rarr; `voz_isolada_en.wav` | Remove instrumental &rarr; `voz_isolada_es.wav` | **100% Idêntico** |
| **3** | **Alteração de Tom (se ativada)** | Aplica pitch shift &rarr; `voz_alterada.wav` | Aplica mesmo pitch shift &rarr; `voz_alterada_en.wav` | Aplica mesmo pitch shift &rarr; `voz_alterada_es.wav` | **100% Idêntico** |
| **4** | **Alinhamento de Vinheta (Intro)** | Injeta `adelay=introMs\|introMs` | Injeta o mesmo `adelay=introMs\|introMs` | Injeta o mesmo `adelay=introMs\|introMs` | **100% Idêntico** |
| **5** | **Trava de Duração e Padding** | `apad,atrim=0:duracaoTotal` | `apad,atrim=0:duracaoTotal` | `apad,atrim=0:duracaoTotal` | **100% Idêntico** |
| **6** | **Trilha de Música de Fundo** | Injeta `caminhoMusicaExtra` em loop contínuo | Injeta a mesma `caminhoMusicaExtra` em loop contínuo | Injeta a mesma `caminhoMusicaExtra` em loop contínuo | **100% Idêntico** |
| **7** | **Audio Ducking (Sidechain)** | Voz PT atenua a música dinamicamente | Voz EN atenua a música dinamicamente | Voz ES atenua a música dinamicamente | **100% Idêntico** |
| **8** | **Efeitos Sonoros (SFX)** | Aplica todos os SFX agendados no tempo exato | Aplica os mesmos SFX nos mesmos milissegundos | Aplica os mesmos SFX nos mesmos milissegundos | **100% Idêntico** |
| **9** | **Mixagem Final (Master)** | `amix` &rarr; `audio_master.mp3` | `amix` &rarr; `audio_master_en.mp3` | `amix` &rarr; `audio_master_es.mp3` | **100% Idêntico** |
| **10** | **Concatenação Final (Stitching)** | Embutido no `video_final.mp4` | Concatena em `audio_final_en.mp3` | Concatena em `audio_final_es.mp3` | **100% Idêntico** |

---

## 4. Passo a Passo de Implementação Detalhado no Código

### Passo 1: Estrutura de Dados ([`Models.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h))
**Objetivo:** Adicionar os campos de seleção independente em `BlockConfig`.

```diff
--- a/Models.h
+++ b/Models.h
@@ -107,6 +107,8 @@ struct BlockConfig {
     int shiftsDemucs;
     bool mudarVoz;
     float tonsVoz;
+    bool extrairAudioIngles;   // true = Baixa (251 Opus), limpa com IA e remixa a trilha em Inglês (EN)
+    bool extrairAudioEspanhol; // true = Baixa (251 Opus), limpa com IA e remixa a trilha em Espanhol (ES)
     std::string caminhoMusicaExtra;
     bool uploadYoutube;
```
* No construtor: `extrairAudioIngles = false; extrairAudioEspanhol = false;`

---

### Passo 2: Persistência em Templates ([`TemplateManager.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp))
**Objetivo:** Salvar e carregar as duas opções no arquivo de configuração `.ini`.

* **Salvar:**
  ```cpp
  store.Write("ExtrairAudioIngles", config.extrairAudioIngles);
  store.Write("ExtrairAudioEspanhol", config.extrairAudioEspanhol);
  ```
* **Carregar:**
  ```cpp
  config.extrairAudioIngles = store.ReadBool("ExtrairAudioIngles", false);
  config.extrairAudioEspanhol = store.ReadBool("ExtrairAudioEspanhol", false);
  ```

---

### Passo 3: Interface do Usuário ([`PanelFonte.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.h) e [`PanelFonte.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp))
**Objetivo:** Permitir ao usuário ligar/desligar cada idioma com precisão para controlar o tempo de processamento do Demucs.

1. **Em `PanelFonte.h`:**
   ```cpp
   wxCheckBox* chkAudioIngles;
   wxCheckBox* chkAudioEspanhol;
   ```
2. **Em `PanelFonte.cpp` (no painel `pnlYoutube`):**
   ```cpp
   wxBoxSizer* sizerMultilingue = new wxBoxSizer(wxHORIZONTAL);
   sizerMultilingue->Add(new wxStaticText(pnlYoutube, wxID_ANY, "Áudios Extras (YouTube):"), 0, wxALIGN_CENTER_VERTICAL | wxRIGHT, 10);

   chkAudioIngles = new wxCheckBox(pnlYoutube, wxID_ANY, "Inglês (EN)");
   chkAudioIngles->SetToolTip("Baixa em Opus 48kHz (Formato 251), limpa com Demucs/BS-RoFormer e gera a faixa em Inglês sincronizada com a nova música.");

   chkAudioEspanhol = new wxCheckBox(pnlYoutube, wxID_ANY, "Espanhol (ES)");
   chkAudioEspanhol->SetToolTip("Baixa em Opus 48kHz (Formato 251), limpa com Demucs/BS-RoFormer e gera a faixa em Espanhol sincronizada com a nova música.");

   sizerMultilingue->Add(chkAudioIngles, 0, wxRIGHT, 15);
   sizerMultilingue->Add(chkAudioEspanhol, 0);

   szYt->Add(new wxStaticText(pnlYoutube, wxID_ANY, ""), 0); // Espaçador
   szYt->Add(sizerMultilingue, 1, wxEXPAND);
   ```
3. **Mapeamento em `GetConfig` e `SetConfig`:**
   ```cpp
   config.extrairAudioIngles = chkAudioIngles->GetValue();
   config.extrairAudioEspanhol = chkAudioEspanhol->GetValue();
   ```

---

### Passo 4: Download Condicional de Alta Fidelidade no YouTube ([`ContentEnhancer.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.cpp))
**Objetivo:** Baixar a faixa `251` (Opus) prioritariamente para os idiomas selecionados, aceitando variantes regionais (`en-US`, `es-US`).

Em `ContentEnhancer::downloadYoutubeContent`:
```cpp
// 1. Download do Áudio em Inglês (Prioridade: Opus 48kHz formato 251)
if (appConfig.extrairAudioIngles && !appConfig.urlYoutube.empty()) {
    std::cout << "[INFO] Baixando faixa de áudio em Inglês (Priorizando Opus 48kHz / Formato 251)...\n";
    std::string cmdEn = "pushd \"" + appConfig.caminhoDestino + "\" && " + ytdlpCmd + 
        " --force-ipv4" + ffmpegLocationArg + 
        " -f \"ba[language^=en][acodec=opus]/ba[language^=en][protocol^=http]/ba[language^=en]\" -x --audio-format mp3 -o \"audio_en.mp3\" \"" + 
        appConfig.urlYoutube + "\" > nul 2>&1 && popd";
    system(cmdEn.c_str());
}

// 2. Download do Áudio em Espanhol (Prioridade: Opus 48kHz formato 251)
if (appConfig.extrairAudioEspanhol && !appConfig.urlYoutube.empty()) {
    std::cout << "[INFO] Baixando faixa de áudio em Espanhol (Priorizando Opus 48kHz / Formato 251)...\n";
    std::string cmdEs = "pushd \"" + appConfig.caminhoDestino + "\" && " + ytdlpCmd + 
        " --force-ipv4" + ffmpegLocationArg + 
        " -f \"ba[language^=es][acodec=opus]/ba[language^=es][protocol^=http]/ba[language^=es]\" -x --audio-format mp3 -o \"audio_es.mp3\" \"" + 
        appConfig.urlYoutube + "\" > nul 2>&1 && popd";
    system(cmdEs.c_str());
}
```

---

### Passo 5: Suporte a Nomes de Saída no Isolador de Voz ([`isolar_voz_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/isolar_voz_core.pyx) e [`ContentEnhancer.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.cpp))
**Objetivo:** Permitir que o Demucs / BS-RoFormer salve saídas específicas para cada idioma (ex.: `voz_isolada_en.wav` e `voz_isolada_es.wav`) sem sobrescrever a voz em português.

1. **Em `isolar_voz_core.pyx`:**
   Adicionar parâmetro opcional `nome_saida`:
   ```python
   def isolar_voz(arquivo_entrada, shifts=1, model_name="htdemucs_ft", nome_saida="voz_isolada.wav"):
       ...
       pasta_destino = os.path.dirname(os.path.abspath(arquivo_entrada))
       arquivo_final = os.path.join(pasta_destino, nome_saida)
   ```
   No `main()`:
   ```python
   saida_val = sys.argv[4] if len(sys.argv) > 4 else "voz_isolada.wav"
   isolar_voz(sys.argv[1], shifts_val, model_val, saida_val)
   ```
   *Compilação automática para `.pyd` via MinGW GCC 64-bit.*

2. **Em `ContentEnhancer.h` e `ContentEnhancer.cpp`:**
   Atualizar `processAudioEffects`:
   ```cpp
   void ContentEnhancer::processAudioEffects(std::string& nomeAudio, const std::string& sufixoSaida = "") {
       fs::path pathAudioAbs = fs::path(appConfig.caminhoDestino) / nomeAudio;
       std::string nomeVozIsolada = "voz_isolada" + sufixoSaida + ".wav";
       std::string nomeVozAlterada = "voz_alterada" + sufixoSaida + ".wav";

       if (appConfig.isolarVoz) {
           std::cout << "Iniciando script Python para isolamento de voz (" << nomeAudio << ")...\n";
           std::vector<std::string> argsIso;
           argsIso.push_back("\"" + pathAudioAbs.string() + "\"");
           argsIso.push_back(std::to_string(appConfig.shiftsDemucs));
           argsIso.push_back("\"" + appConfig.modeloIsolamento + "\"");
           argsIso.push_back("\"" + nomeVozIsolada + "\"");
           pythonBridge.executarScript("isolar_voz.py", argsIso, "Isolamento de voz com IA");
           
           if (fs::exists(fs::path(appConfig.caminhoDestino) / nomeVozIsolada)) {
               nomeAudio = nomeVozIsolada;
               pathAudioAbs = fs::path(appConfig.caminhoDestino) / nomeAudio;
               std::cout << "Audio original substituido pela voz isolada: " << nomeVozIsolada << "\n";
           }
       }
       ...
   }
   ```

---

### Passo 6: Atualização do `AudioProcessor` ([`AudioProcessor.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/AudioProcessor.h) e [`.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/AudioProcessor.cpp))
**Objetivo:** Permitir passar o nome de saída (`audio_master_en.mp3`, `audio_master_es.mp3`).

Em `AudioProcessor.h`:
```cpp
std::string generateMasterAudio(
    const std::string& narrationFile, 
    bool hasNarration, 
    double videoDuration,
    double introDuration, 
    const std::vector<SfxEvent>& sfxEvents,
    const std::string& outputFilename = "audio_master.mp3"
);
```
Em `AudioProcessor.cpp`:
`std::string audioMasterFile = outputFilename;`

---

### Passo 7: Orquestração no [`BlockProcessor.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp)
**Objetivo:** Rodar a limpeza com Demucs e a nova mixagem para cada idioma marcado de forma rigorosamente isomórfica.

```cpp
// 1. Áudio Principal (Português)
// (Já passou pelo processAudioEffects na Fase 2 e agora gera o master)
std::string audioMasterFile = audioProcessor.generateMasterAudio(m_nomeAudio, m_temAudio, duracaoTotalAudio, duracaoIntro, sfxList, "audio_master.mp3");
bool temAudioMaster = !audioMasterFile.empty();

// 2. Faixa em Inglês (se ativada)
if (blockConfig.extrairAudioIngles && fs::exists(blockPath / "audio_en.mp3")) {
    std::cout << "  -> Limpando áudio em Inglês com IA (Demucs/BS-RoFormer)...\n";
    if (logCtrl) logCtrl->AppendText("  -> Limpando Dublagem em Inglês (Demucs/BS-RoFormer)...\n");
    
    std::string vocalEn = "audio_en.mp3";
    m_enhancer->processAudioEffects(vocalEn, "_en"); // Gera voz_isolada_en.wav via Demucs
    
    std::cout << "  -> Mixando trilha master em Inglês com nova música e SFX...\n";
    audioProcessor.generateMasterAudio(vocalEn, true, duracaoTotalAudio, duracaoIntro, sfxList, "audio_master_en.mp3");
}

// 3. Faixa em Espanhol (se ativada)
if (blockConfig.extrairAudioEspanhol && fs::exists(blockPath / "audio_es.mp3")) {
    std::cout << "  -> Limpando áudio em Espanhol com IA (Demucs/BS-RoFormer)...\n";
    if (logCtrl) logCtrl->AppendText("  -> Limpando Dublagem em Espanhol (Demucs/BS-RoFormer)...\n");
    
    std::string vocalEs = "audio_es.mp3";
    m_enhancer->processAudioEffects(vocalEs, "_es"); // Gera voz_isolada_es.wav via Demucs
    
    std::cout << "  -> Mixando trilha master em Espanhol com nova música e SFX...\n";
    audioProcessor.generateMasterAudio(vocalEs, true, duracaoTotalAudio, duracaoIntro, sfxList, "audio_master_es.mp3");
}
```

---

### Passo 8: Stitching Final de Múltiplos Blocos ([`seletor_impl.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/seletor_impl.cpp))
Se houver múltiplos blocos unidos em `video_final.mp4`:
* Concatena os `audio_master_en.mp3` em **`audio_final_en.mp3`**.
* Concatena os `audio_master_es.mp3` em **`audio_final_es.mp3`**.

---

## 5. Resumo dos Arquivos Impactados

| Arquivo | Mudança | Risco |
|---|---|---|
| [`Models.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h) | `extrairAudioIngles` e `extrairAudioEspanhol` em `BlockConfig` | Zero |
| [`TemplateManager.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp) | Salvar/Carregar os 2 novos campos no `.ini` | Zero |
| [`PanelFonte.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.h) / [`.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp) | Checkboxes `Inglês (EN)` e `Espanhol (ES)` no painel | Zero |
| [`isolar_voz_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/isolar_voz_core.pyx) | Parâmetro opcional `nome_saida` (ex: `voz_isolada_en.wav`) | Baixo |
| [`ContentEnhancer.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.h) / [`.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ContentEnhancer.cpp) | Download forçando Opus 48kHz (`251`) e `processAudioEffects` com sufixo | Baixo |
| [`AudioProcessor.h`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/AudioProcessor.h) / [`.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/AudioProcessor.cpp) | Parâmetro `outputFilename` | Zero |
| [`BlockProcessor.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp) | Pipeline completo: Download Opus &rarr; Demucs &rarr; Master Remixed | Baixo |
| [`seletor_impl.cpp`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/seletor_impl.cpp) | Concatenação de `audio_final_en.mp3` e `audio_final_es.mp3` | Baixo |
