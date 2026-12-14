# Arquitetura: Módulo de Introdução (Intro)

Este documento descreve o fluxo de dados e execução do módulo de Introdução do Seletor TikTok. Ele abrange desde a interface de usuário (onde se escolhe um vídeo pronto ou uma intro dinâmica em texto) até o tratamento final e injeção do vídeo na timeline do renderizador.

---

## 1. Fluxograma de Execução

```mermaid
flowchart TD
    UI["Frontend: PanelFonte.cpp"] -->|"Opção 1: Vídeo Externo"| UI_VIDEO["caminhoIntro = path/to/video.mp4"]
    UI -->|"Opção 2: Texto Dinâmico"| UI_TEXTO["usarIntroTexto = True\n+ Texto UTF-8, Cores, Fonte e Duração"]

    UI_VIDEO --> APP["AppConfig / BlockConfig"]
    UI_TEXTO --> APP

    UI_TEXTO --> PREVIEW_BTN["Botão Prévia da capa"]
    PREVIEW_BTN --> PREVIEW_TEMP["FFmpeg gera intro_preview.mp4 temporário\ncom texto UTF-8 e opções atuais"]
    PREVIEW_TEMP --> CENTRAL_PLAYER["SeletorFrame -> PanelPreview::LoadMedia\nPlayer central (aba Player de Mídia)"]

    APP --> BP["BlockProcessor.cpp\n(Áudio/Legendas + Gate visual_sig x audio_sig)"]
    BP --> GATE{"visual_sig igual ao\nblock_render_meta.txt?"}
    GATE -->|"Sim (Cache 0s / Remux -c:v copy <1s)"| SKIP_INTRO["Pula geração da Intro\n(reusa intro_dur salvo p/ adelay do áudio)"]
    GATE -->|"Não (Mudança Visual / 1ª vez)"| COND{"usarIntroTexto == True?"}

    COND -->|"Sim"| TXT_BIN["Grava intro_text.txt em UTF-8 binário\n(sem BOM e sem CR '\\r')"]
    TXT_BIN --> FFMPEG_TEXTO["FFmpeg pushd temp_block_N:\ndrawtext=textfile='intro_text.txt':expansion=none\n+ Escala Responsiva (720p/1080p/4K)"]
    FFMPEG_TEXTO -->|"Gera"| INTRO_GEN["intro_generated.mp4"]
    INTRO_GEN --> OVERWRITE["Sobrescreve: caminhoIntro = intro_generated.mp4"]
    OVERWRITE --> TB["TimelineBuilder.cpp"]

    COND -->|"Não"| TB

    TB --> PROCESS_INTRO["Função: processIntro"]
    PROCESS_INTRO --> FFMPEG_CROP["FFmpeg: Scale, Crop Aspect Ratio\nRemove Áudio -an"]
    FFMPEG_CROP -->|"Salva"| VID_INTRO["vid_intro.mp4"]

    VID_INTRO --> INJECT["tempFiles.insert no Índice 0\n+ salva intro_dur em block_render_meta.txt"]
    INJECT --> FINAL_RENDER["Concatenação Final"]
```

---

## 2. Detalhamento dos Componentes e Funções

### A. Interface do Usuário (`PanelFonte.cpp`)
Responsável por capturar a intenção do usuário no `wxCollapsiblePane` da aba Fonte.
- **Caminho 1 (Vídeo Estático):** O usuário usa o `wxFilePickerCtrl` para selecionar um arquivo `.mp4`/`.mkv`. O caminho físico absoluto é salvo na variável `config.caminhoIntro`.
- **Caminho 2 (Texto Dinâmico):** Se a caixa `chkUsarIntroTexto` estiver marcada, a interface oculta o seletor de arquivos e captura os parâmetros da UI (Texto multilinha UTF-8, Cor de Fundo, Cor do Texto, Fonte e Duração). Esses dados são salvos na estrutura unificada `AppConfig`.
- **Prévia da capa:** O `wxTextCtrl` multilinha permite inserir quebras de linha e oferece uma altura inicial ampliada. O botão `Prévia da capa` fica junto dos controles de duração, cores e tamanho, e só é habilitado com a introdução por texto ativa e texto preenchido.
- **Integração com o player central:** O callback sobe de `PanelFonte` para `BlockEditorPanel`, que coleta a configuração completa do bloco, e chega a `SeletorFrame`. O frame grava o texto UTF-8 sem `\r`, gera `intro_preview.mp4` temporário com o formato, resolução, cores, tamanho e duração atuais, abre a aba `Player de Mídia`, carrega a mídia por `PanelPreview::LoadMedia` e inicia a reprodução. Essa prévia não altera `caminhoIntro` nem os arquivos de renderização do bloco. A mídia temporária anterior é removida ao gerar outra prévia, e a última ao fechar a janela.

### B. Geração Dinâmica de Texto Blindada em UTF-8 (`BlockProcessor.cpp`)
Após a aquisição rápida de áudio/legendas e somente caso o **Gate `visual_sig`** detecte mudança visual (evitando invocar o FFmpeg em *Block Cache Hits `0s`* ou *Stream Remuxing `-c:v copy`* de música/volumes, que reutilizam `intro_dur` salvo em `block_render_meta.txt` para o `adelay` da narração):
```cpp
if (blockConfig.usarIntroTexto && !blockConfig.introTexto.empty())
```
- **Passagem *Out-of-Band* Binária UTF-8 (`intro_text.txt`):** Para evitar o *Mojibake* (`UTF-8` lido como `Windows-1252` / `CP_ACP` por `ucrtbase.dll!system()`) e preservar `:`, `%`, `&` e aspas, o backend grava os bytes UTF-8 puros (sem BOM e filtrando `\r` para evitar caixas `.notdef` no FreeType2) em `temp_block_N/intro_text.txt` via `std::ios::binary`.
- **Renderização Responsiva (`720p`/`1080p`/`4K`):** Executa em `pushd "<blockPath>"` o filtro `lavfi color` + `drawtext=textfile='intro_text.txt':expansion=none:fontfile='arial.ttf'`, escalonando a resolução (`getTargetResolutionStr`) e `introFontSize * scaleFactor`.
- **Sobrescrita Inteligente:** O vídeo gerado é salvo como `intro_generated.mp4` e atribuído a `blockConfig.caminhoIntro = introPath.string()`. A partir desse ponto, o `TimelineBuilder` o trata exatamente como um vídeo de introdução convencional.

### C. Padronização e Encaixe (`TimelineBuilder.cpp`)
A classe responsável por costurar todos os blocos na linha do tempo executa a função `TimelineBuilder::processIntro()`.

- **Filtros de Enquadramento (`force_original_aspect_ratio`):** Uma introdução que foi gravada deitada (16:9) quebraria a imersão de um vídeo TikTok (9:16). Para evitar isso, a engine corta e aproxima (`crop` e `scale`) as bordas laterais do vídeo original, garantindo que ele preencha a tela do formato sem achatar a imagem.
- **Segurança de Áudio (`-an`):** A trilha de áudio da introdução é sumariamente cortada para impedir vazamentos de ruídos do vídeo original por cima da locução final do bloco principal. O output é salvo como `vid_intro.mp4`.
- **Injeção Forçada na Timeline:** Com o vídeo polido, ele descobre a duração final (`getMediaDuration`) e o insere na "cabeça" da lista de processamento:
```cpp
tempFiles.insert(tempFiles.begin(), nomeIntro);
clipDurations.insert(clipDurations.begin(), introDuration);
```
O método `insert(begin())` funciona como um "furador de fila", garantindo matematicamente que, ao concatenar a `std::vector`, a introdução (estática ou animada em texto) seja o milissegundo zero do vídeo final.
