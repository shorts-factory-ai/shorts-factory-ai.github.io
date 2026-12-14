# Arquitetura: PiP (Picture-in-Picture) Narrador

Este documento detalha o fluxo completo da funcionalidade PiP (Picture in Picture) implementada na arquitetura C++ do desktop app. A funcionalidade extrai o vídeo original do YouTube (rosto do locutor) e o insere de forma intervalada e mascarada sobre as mídias de fundo.

---

## 1. Fluxo de Dados e Decisão (Visão Geral)

```mermaid
flowchart TD
    UI[Frontend: PanelVideo.cpp] --> |Configura pipActive, Posição, Intervalo e Duração| APP[AppConfig]
    APP --> CE[ContentEnhancer.cpp]
    
    CE --> |pipActive = True| YTDLP{yt-dlp baixa vídeo?}
    YTDLP -->|Sucesso| MP4[Salva 'video_narrador.mp4']
    YTDLP -->|Falha bloqueio YT| ANDROID[Bypass Android: Baixa apenas MP3]
    
    MP4 --> EXTRACT[FFmpeg extrai MP3 do MP4]
    EXTRACT --> MIXER[Pipeline de Áudio continua]
    ANDROID --> MIXER
    
    MIXER --> BP[BlockProcessor.cpp]
    BP --> |pipActive = True E video_narrador.mp4 existe| PIP_MANAGER[PipManager.cpp]
    BP --> |video_narrador.mp4 não existe| FALLBACK[Fallback: Ignora PiP, renderiza apenas fundo/áudio/legenda]
    
    PIP_MANAGER --> FFMPEG[Filtros Matemáticos no FFmpeg Builder]
```

---

## 2. Componentes Principais

### A. Frontend (`PanelVideo.cpp`)
A configuração da interface expõe os parâmetros chaves em um grupo de painel (*wxCollapsiblePane*):
* **Ativação**: Um simples checkbox para ligar o efeito.
* **Posicionamento**: Esquerda, Centro, ou Direita.
* **Máscara (Fade)**: Cortes em formas estéticas (Circular, Lateral, Vertical).
* **Dinâmica de Exibição**: `pipInterval` (Ex: Ficar oculto por 20 segundos) e `pipDuration` (Ex: Aparecer por 10 segundos).

### B. Módulo de Aquisição (`ContentEnhancer.cpp`)
O backend possui um downloader flexível de alta redundância. Se o PiP for solicitado:
1. Ele substitui a flag original de "apenas áudio" por `-f "best[ext=mp4]/best"`, exigindo que o vídeo do rosto acompanhe.
2. Extrai o áudio manualmente para que o sistema de mixagem principal não sofra alterações.
3. **Resiliência (Fallback Graceful Degradation):** Se as restrições do YouTube travarem o download de vídeo (tentativas primárias), o sistema faz *bypass* forçando a API de Android, que baixa apenas o MP3. Isso impede crashes na cadeia posterior, sacrificando apenas o elemento visual do PiP, mas salvando todo o processamento de áudio/legenda.

### C. Módulo de Renderização e Filtros Matemáticos (`BlockProcessor.cpp`)
Para que o Avatar apareça magicamente a cada X segundos, a abordagem tradicional exigiria cortar fisicamente o vídeo em fragmentos e juntá-los, estourando memória e ciclos de CPU. 
Em vez disso, a arquitetura injeta uma **expressão matemática dinâmica** direto no comando do FFmpeg:

```bash
:enable='gte(t,INTRO)*lt(mod(t-INTRO,CYCLE),DURATION)'
```

**Como Funciona essa Álgebra Visual?**
- `gte(t, INTRO)`: O PiP nunca aparece durante a intro (tempo zero).
- `mod(t-INTRO, CYCLE)`: Ao aplicar o resto de divisão (módulo) sobre o ciclo total (Intervalo + Duração), o contador interno do FFmpeg é ciclado (volta ao zero no fim de cada ciclo).
- `lt(..., DURATION)`: Verifica se estamos nos "primeiros 10 segundos" desse ciclo. A multiplicação `*` atua como uma porta lógica `AND`. 

Se o cálculo resultar em `1`, o FFmpeg desenha o rosto do narrador na tela. Se for `0`, ele ignora. Tudo isso na velocidade da memória da GPU.

### D. Segurança Operacional (Evitando Crashes de Pipeline)
Existe uma salvaguarda dupla:
1. `if (blockConfig.useAnimeAvatar)`: Se um VTuber / Anime foi solicitado para o vídeo atual, ele toma prioridade absoluta e o PiP do YouTube é completamente ignorado no backend, não sobrepondo os canais.
2. `fs::exists(blockPath / "video_narrador.mp4")`: A simples inexistência física do arquivo desarma perfeitamente as diretrizes matemáticas. O arquivo pode sumir seja por falha no download ou restrições, mas o processo final do clipe sai ileso.
