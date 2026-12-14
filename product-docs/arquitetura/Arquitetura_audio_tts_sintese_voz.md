# 🎙️ Arquitetura Técnica: Motor TTS Híbrido (Gemini 2.5/3.1 + Epidemic Sound MCP), Música Local/MCP e Geração Unificada de Roteiros

Este documento descreve a arquitetura ponta a ponta do subsistema **"IA (Gerar Roteiro + TTS)"**, do motor de síntese vocal em CPU (*Cortes IA*) e da integração de **Vozes e Músicas via Model Context Protocol (MCP)** do **Shorts Factory AI / Seletor de Conteúdo**, detalhando o fluxo entre a interface gráfica C++ (`wxWidgets`), a orquestração em duas fases (*Human-in-the-Loop*) e os núcleos compilados em Cython (`gerar_roteiro_core.pyx`, `narrador_cpu_core.pyx` e `epidemic_mcp_core.pyx`).

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Tecnologia / Padrão Adotado | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Motor de Síntese Vocal (TTS)** | **Híbrido Estrito: Gemini 2.5 Flash TTS (Padrão Econômico), Gemini 3.1 Flash TTS & Epidemic Sound Voices (MCP)** | Permite escolher explicitamente entre economia (`2.5`, 2x mais barato), máxima atuação (`3.1`) ou vozes/Voice Replicas da assinatura Epidemic Sound Pro via MCP — sem fallback cruzado silencioso. |
| **Cliente MCP Nativo (Voz + Música)** | **JSON-RPC 2.0 sobre Streamable HTTP/SSE (`epidemic_mcp_core.pyx`)** | Um único módulo Python/Cython sobre `requests` (zero novas dependências pip) com introspecção dinâmica `tools/list` (Beta-Proof) atendendo tanto TTS (`GenerateVoiceover`) quanto Música (`SearchRecordings`, `DownloadRecording`, `EditRecording`). |
| **Direção de Atuação Vocal** | **Acoustic Prompt Conditioning (`# Director's note`)** | Controla prosódia, respiração, velocidade, emoção e sotaque regional (`pt-BR`, `en-US`, `es-LA`) nos motores Gemini sem tags SSML quebradiças. |
| **Transporte de Configuração** | **Composite Token Serialization (`Voz|Estilo[@@NONARR=1]@@P1=Voz|Estilo~Nome...@@P20=...@@ENGINE=...`)** | Empacota Narrador opcional, até 20 personagens (`P1..P20`), nomes personalizados (`~Nome`), flag de diálogo puro (`NONARR=1`) e o motor ativo (`gemini25` \| `gemini31` \| `epidemic`) com separador `@@`, preservando 100% de compatibilidade com CLI e `templates.ini`. |
| **Resiliência de Créditos (Cache)** | **Pre-DSP Raw PCM Disk Cache (`tts_cache/<sha256>.pcm`)** | Reaproveita blocos PCM 24 kHz já sintetizados em caso de queda de rede ou edição parcial do roteiro a **0 créditos / $0.00**, aplicando RMS e fade de 10 ms apenas na costura final. |
| **Decodificação e Container de Áudio** | **Raw Linear PCM (`audio/L16` ou FFmpeg `pipe:1`) ➔ RIFF/WAVE (`struct.pack`) ➔ MP3 (`FFmpeg`)** | Padroniza tanto Gemini quanto Epidemic Sound em PCM linear 24 kHz / 16-bit mono antes da costura *gapless*, acoplando cabeçalho RIFF/WAVE de 44 bytes antes da conversão para `audio_bg.mp3`. |
| **Motor de Roteiro (Fase 1)** | **Cascata Gemini 3.x + Plano C (`models.list`) + Google Search Grounding** | Substitui o `g4f` por chamadas oficiais com descoberta dinâmica de modelos, busca web em tempo real (`google_search`) e filtragem de *Thinking Tokens*. |
| **Engenharia de Títulos (Fase 2A)** | **Motor RAG Vetorial Local (`rag_titles_engine_core`) + Cache CAS (`rag_meta_<sha256>.txt`)** | Vetoriza o roteiro aprovado na CPU via `FastEmbed (BGE-M3)` e persiste em `tts_cache/` se `sucesso_rag == True`, restaurando `titulo_descricao.txt` em `~1ms` (`$0.00`) caso o roteiro não mude. |
| **Alinhamento de Legendas (Fase 2C)** | **OpenAI Whisper (`small`, `word_timestamps=True`) + Cache CAS (`whisper_<sha256>`)** | Indexa `.srt` / `.ass` (e o áudio com ênfase `_emph.mp3`) pelo `SHA-256` dos bytes de `audio_bg.mp3` + parâmetros visuais, evitando minutos de CPU `FP32` em retomadas e recalculando automaticamente se 1 palavra mudar. |
| **Credenciais (SSOT)** | **Persistência Unificada em `google_key.txt` e `epidemic_key.txt` (`PanelGeral.cpp`) + Sanitização `utf-8-sig`** | Garante que as chaves configuradas na aba Geral alimentem todos os módulos (`gerar_roteiro`, `narrador_cpu`, `epidemic_mcp_cli`, `ShortFactures`, `PanelMusic`), sejam higienizadas contra BOM UTF-8 (`\ufeff`), aspas e prefixo `"Bearer "` duplicado (`_limpar_token_epidemic`), e sejam removidas automaticamente de `dist/` pelo `build_release.bat`. |

---

## 2. Diagrama de Fluxo Ponta a Ponta

```mermaid
flowchart TD
    subgraph GUI["1. Camada de Interface (wxWidgets C++)"]
        PG["PanelGeral.cpp\n• Persiste google_key.txt, openai_key.txt e epidemic_key.txt (SSOT)\n• Botao Testar MCP (--action test)\n• Define idioma global (pt / en / es)"]
        PF["PanelFonte.cpp & PanelPreview.cpp\n• Motor TTS: Gemini 2.5 (Padrao) / Gemini 3.1 / Epidemic MCP\n• Sincroniza Vozes + Voice Replicas (epidemic_voices_cache.txt)\n• Elenco 1-3 vozes (NARRADOR / P1 / P2) + Duracao ate 60 min\n• Serializa: config.voz = Voz|Estilo@@P1=...@@P2=...@@ENGINE=..."]
        PM["PanelMusic.cpp\n• Origem: Biblioteca musica/ + Playlists OU Arquivo Local no PC\n• EpidemicMusicDialog (SearchRecordings / DownloadRecording / EditRecording)"]
        SF["ShortFactures.cpp (Cortes IA)\n• Seletor Modelo TTS: Gemini 2.5 (Padrao) / Gemini 3.1\n• Envia argv[4] estrito para narrador_cpu.py"]
    end

    subgraph CPP["2. Orquestracao C++ (BlockProcessor & ScriptGenerator)"]
        BP["BlockProcessor::processar()\n• Cria sandbox temp_block_N\n• Fail-Fast: propaga excecao se audio IA falhar"]
        SG1["ScriptGenerator::generate() - Fase 1\n• Invoca gerar_roteiro.py (arg 18 = 1) ou usa Roteiro Local"]
        MODAL["RoteiroDialog (Human-in-the-Loop)\n• Exibe roteiro_gerado.txt (timer 60s)\n• Permite Editar / Regenerar / Aprovar"]
        SG2["ScriptGenerator::generate() - Fase 2\n• Salva roteiro aprovado e invoca gerar_roteiro.py (arg 18 = 2)"]
    end

    subgraph MCP_LAYER["3. Cliente MCP Unico (epidemic_mcp_core.pyx + epidemic_mcp_cli.py)"]
        MCP["EpidemicMCPClient (Python/Cython)\n• Streamable HTTP + Mcp-Session-Id + SSE UTF-8\n• Contratos GraphQL Aninhados (input / options / query)\n• Vozes + Replicas & Busca/Download/EditRecording (10-300s)"]
    end

    subgraph PY["4. Nucleos de Sintese Cython (gerar_roteiro_core.pyx & narrador_cpu_core.pyx)"]
        UNPACK["Desempacotamento Unificado\n• Extrai elenco 1-3 vozes, @@ENGINE= e genero (Gemini/Epidemic)"]
        F1["FASE 1: executar_gemini_cpu_diretor()\n• Cascata Gemini 3.x + Google Search + Plano C\n• Filtra part.thought e salva roteiro_gerado.txt"]
        F2_RAG["FASE 2A: Motor RAG Universal\n• processar_metadados_com_rag() -> titulo_descricao.txt"]
        CACHE["Cache Pre-DSP SHA-256\n• temp_block_N/tts_cache/hash.pcm (0 creditos em retries)"]
        F2_GEM["Rota Estrita Gemini (gemini25 / gemini31)\n• Chunks ~85 palavras + Prompt Canonico + Temp 0.35 + Seed\n• BLOCK_NONE + Auditoria SAFETY/PCM + Bisseccao\n• Zero fallback cruzado (2.5 <-> 3.1 <-> Epidemic)"]
        F2_EPI["Rota Estrita Epidemic Sound (epidemic)\n• Chunks ~180 palavras / 1100 chars\n• Generate -> Poll -> Download -> FFmpeg pipe:1 PCM 24kHz\n• Zero fallback para Gemini"]
        DSP["Pipeline DSP Unificado + Whisper\n• Active-Speech RMS + Peak Guard 31500\n• Fade 10ms + Pausas Dinamicas (220ms/340ms) -> RIFF 44B -> audio_bg.mp3\n• Alinhamento Whisper -> legenda.srt / legenda.ass"]
        NCPU["narrador_cpu_core.pyx (Cortes IA)\n• ThreadPoolExecutor estrito (gemini25 padrao / gemini31)"]
    end

    PG -->|"--action test"| MCP
    PF -->|"--action list-voices"| MCP
    PM -->|"--action search-music / download-music"| MCP
    PG --> BP
    PF --> BP
    BP --> SG1
    SG1 --> UNPACK
    UNPACK --> F1
    F1 --> MODAL
    MODAL --> SG2
    SG2 --> F2_RAG
    F2_RAG --> CACHE
    CACHE -->|"gemini25 / gemini31"| F2_GEM
    CACHE -->|"epidemic"| F2_EPI
    F2_EPI -->|"Lazy Handshake (apenas em Cache Miss)"| MCP
    F2_GEM --> DSP
    F2_EPI --> DSP
    SF --> NCPU
```

---

## 3. Catálogo de Vozes e Matriz de Condicionamento Acústico (`# Director's note`)

### 3.1. As 8 Vozes Nativas (Gemini TTS)
Configuradas em `PanelFonte.cpp` (`choiceVozIA`), todas são multilíngues nativas:

| Identificador (`voice_name`) | Timbre / Perfil Vocal | Mapeamento de Retrocompatibilidade (`templates.ini` antigos) |
| :--- | :--- | :--- |
| **`Achird`** | Masculina — Firme, narrativa, estilo documentário | Padrão para `pt-BR-AntonioNeural` e fallback geral |
| **`Charon`** | Masculina — Grave, profunda e séria | Padrão para `en-US-GuyNeural` |
| **`Fenrir`** | Masculina — Energética, rápida e incisiva | — |
| **`Orus`** | Masculina — Madura, equilibrada e corporativa | — |
| **`Puck`** | Masculina — Jovem, expressiva e conversacional | — |
| **`Kore`** | Feminina — Clara, firme, emotiva e envolvente | Padrão para `pt-BR-FranciscaNeural` |
| **`Aoede`** | Feminina — Suave, natural, acolhedora e fluida | Padrão para `en-US-JennyNeural` |
| **`Zephyr`** | Feminina — Brilhante, moderna e dinâmica | — |

### 3.2. Os 6 Presets de Personalidade (`choiceEstiloVozIA`)
A personalidade selecionada atua em **dupla camada**: orienta a redação do roteiro AIDA na Fase 1 e injeta a `# Director's note` acústica na Fase 2:

| Preset na Interface | `# Director's note` Injetada no Gemini Flash TTS |
| :--- | :--- |
| **Documentário Dinâmico** | `Style: Professional, authoritative documentary narrator. Pace: Fast, energetic, no dead air. Accent: {sotaque_tts}.` |
| **Conversa Calma** | `Style: Calm, warm, intimate and soothing conversation, like talking to a close friend. Pace: Slow, relaxed, with natural gentle pauses. Accent: {sotaque_tts}.` |
| **Voz Apaixonada / Emocional** | `Style: Passionate, deeply emotional, affectionate and expressive voice full of feeling. Pace: Moderate, melodic and heartfelt. Accent: {sotaque_tts}.` |
| **Reflexivo / Poético** | `Style: Wise, reflective, poetic and serene storyteller. Pace: Measured, thoughtful, with meaningful pauses. Accent: {sotaque_tts}.` |
| **Suspense / Mistério** | `Style: Mysterious, tense, low-pitched and intriguing, almost a whisper that grabs attention. Pace: Suspenseful and dramatic. Accent: {sotaque_tts}.` |
| **Animado / Viral** | `Style: Enthusiastic, vibrant, high-energy and captivating short-form creator. Pace: Fast, dynamic and engaging. Accent: {sotaque_tts}.` |

---

## 4. Engenharia Low-Level do Stream de Áudio (PCM ➔ RIFF/WAVE ➔ MP3)

### 4.1. Por que o Empacotamento RIFF/WAVE é Necessário?
A chamada `client.models.generate_content_stream()` com `response_modalities=["audio"]` transmite fragmentos binários (`inline_data.data`) codificados em **Linear PCM de 16 bits assinado (*little-endian*), 24.000 Hz, 1 Canal (Mono)** (`mime_type = "audio/L16;rate=24000"`).

Como o fluxo PCM bruto não possui cabeçalho de container, as funções `parse_audio_mime_type()` e `convert_to_wav()` constroem manualmente o cabeçalho **RIFF/WAVE de 44 bytes** na memória RAM utilizando `struct.pack("<4sI4s4sIHHIIHH4sI", ...)`:

| Offset (Bytes) | Campo RIFF/WAVE | Valor Calculado | Formato `struct` |
| :---: | :--- | :--- | :---: |
| `0 - 3` | `ChunkID` | `b"RIFF"` | `4s` |
| `4 - 7` | `ChunkSize` | `36 + len(audio_data)` | `I` (uint32) |
| `8 - 11` | `Format` | `b"WAVE"` | `4s` |
| `12 - 15` | `Subchunk1ID` | `b"fmt "` | `4s` |
| `16 - 19` | `Subchunk1Size` | `16` (PCM) | `I` (uint32) |
| `20 - 21` | `AudioFormat` | `1` (Linear Quantization) | `H` (uint16) |
| `22 - 23` | `NumChannels` | `1` (Mono) | `H` (uint16) |
| `24 - 27` | `SampleRate` | `24000` Hz | `I` (uint32) |
| `28 - 31` | `ByteRate` | `SampleRate * BlockAlign` (`48000`) | `I` (uint32) |
| `32 - 33` | `BlockAlign` | `NumChannels * (BitsPerSample // 8)` (`2`) | `H` (uint16) |
| `34 - 35` | `BitsPerSample` | `16` bits | `H` (uint16) |
| `36 - 39` | `Subchunk2ID` | `b"data"` | `4s` |
| `40 - 43` | `Subchunk2Size` | `len(audio_data)` | `I` (uint32) |

Após acoplar os 44 bytes ao buffer PCM, o arquivo `.wav` temporário é transcodificado via FFmpeg (`-c:a libmp3lame -q:a 2`) para `temp_block_N/audio_bg.mp3`, mantendo compatibilidade estrita com o `ScriptGenerator.cpp` e o `BlockProcessor.cpp`.

### 4.2. Isolamento Estrito de Motores, Cache SHA-256 e Cliente MCP Epidemic Sound
Para suportar produções diárias longas (~30 min/dia) com controle total de custos e consistência de timbre, a Fase 2B adota **execução estrita sem fallback cruzado**:
1. **`gemini25` (Padrão Econômico):** executa exclusivamente `gemini-2.5-flash-preview-tts` (`$10/1M` tokens de áudio de saída — metade do custo do `3.1`).
2. **`gemini31` (Seleção Manual):** executa exclusivamente `gemini-3.1-flash-tts-preview` (`$20/1M` tokens de saída) para cenas que demandem atuação máxima.
3. **`epidemic` (Seleção Manual — Plano Pro / *Voice Replicas*):** aciona o cliente MCP nativo em Python/Cython ([epidemic_mcp_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/epidemic_mcp_core.pyx)), comunicando-se via **JSON-RPC 2.0 sobre Streamable HTTP/SSE** (`Mcp-Session-Id`) com decodificação UTF-8 forçada (`resp.encoding = "utf-8"` quando `charset=` não vem no `Content-Type`, contornando o padrão RFC 2616 `ISO-8859-1` do `requests`). Cada chunk (`<= 180 palavras / 1100 chars`) é decodificado via FFmpeg `pipe:1` para PCM 24 kHz mono e unificado no mesmo pipeline DSP (Active-Speech RMS + Fade 10 ms + Pausas Dinâmicas).
4. **Contratos GraphQL Aninhados do Servidor MCP Epidemic Sound (Validados via `tools/list`):**
   | Ferramenta MCP | Payload Esperado (GraphQL Input Wrapper) | Campo de Saída Principal |
   | :--- | :--- | :--- |
   | **`ListVoices` / `ListUserGeneratedVoices`** | `{"offset": 0, "limit": 100}` | `nodes[*]` (`id`, `title`, `languageCode`, `languages`, `metadata.gender`) |
   | **`GenerateVoiceover`** | `{"input": {"voiceId": UUID, "text": str, "languageCode": "pt-BR"\|"en"\|"es-419"}}` | `{id, status: DONE\|GENERATING\|FAILED, failedReason}` |
   | **`PollVoiceoverGenerationStatus`** | `{"id": UUID}` | `{id, status, failedReason}` |
   | **`DownloadVoiceover`** | `{"input": {"id": UUID}}` | `{"assetUrl": "https://..."}` |
   | **`SearchRecordings`** | `{"query": {"term": str}, "filter": {"vocals": false}, "sort": {"by": "RELEVANCE", "order": "DESCENDING"}, "first": 15}` | `nodes[*].recording` (`id`, `title`, `bpm`, `audioFile.durationInMilliseconds`, `credits`, `tags`) |
   | **`DownloadRecording`** | `{"id": UUID, "options": {"fileType": "MP3", "stemType": "FULL"}}` | `{"assetUrl": "https://..."}` |
   | **`EditRecording` ➔ `PollEditRecordingJob` ➔ `DownloadRecordingEdit`** | `{"id": UUID, "input": {"targetDurationMs": 10000..300000, "downloadAudioFormat": "MP3", "skipStems": true, "maxResults": 1, "forceDuration": true}}` ➔ `{"id": jobId}` ➔ `{"input": {"jobId": jobId, "editId": editId}}` | `{"assetUrl": "https://..."}` |
5. **Zero Fallback Cruzado + *Fail-Fast* + Cache Pré-DSP (`tts_cache/<sha256>.pcm`):** o motor nunca salta silenciosamente entre `Gemini` e `Epidemic` (nem entre `2.5` e `3.1`). Em caso de esgotamento de créditos ou falha de síntese, o [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp#L139-L143) propaga a exceção imediatamente (*fail-fast*, evitando render mudo com 0 clipes), mantendo todos os blocos PCM brutos já sintetizados salvos em `tts_cache/` para retomada a **0 créditos / $0.00**.
6. **Paridade na Aba *Cortes IA* ([ShortFactures.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ShortFactures.cpp) & [narrador_cpu_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/narrador_cpu_core.pyx)):** oferece seletor explícito `Gemini 2.5` (padrão) vs. `Gemini 3.1` passado via `sys.argv[4]`.
7. **Reuso do Cliente MCP na Aba *Música* ([PanelMusic.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelMusic.cpp)):** o mesmo módulo `epidemic_mcp_core.pyx` / `epidemic_mcp_cli.py` alimenta o diálogo `EpidemicMusicDialog` (`SearchRecordings`, `DownloadRecording` e `EditRecording` 10–300s), coexistindo com a biblioteca local (`musica/` + playlists) e o novo seletor de **Arquivo Local no PC (qualquer pasta)**.
8. **Firewall Binário de Mídia e Prevenção de Colisão de Demuxer (`AVERROR(EINVAL)` / `-22`):** `_extrair_url_de_objeto(..., apenas_audio=True)` descarta `avatarUrl` / imagens durante `PollVoiceoverGenerationStatus` (forçando a chamada a `DownloadVoiceover`), valida *Magic Bytes* (`ID3`, `RIFF...WAVE`, `OggS`, `ftyp`) nos primeiros 512 bytes e utiliza extensão temporária `.mp3` com captura diagnóstica de `stderr` e `_detectar_ffmpeg()` multi-diretório.
9. ***Lazy Reactive Semantic Sanitization* + *Dual-Key SHA-256 Caching* (`TEXT_MODERATION_REJECTED`):** mantém o roteirista Gemini 100% livre na Fase 1 (zero *Creative Flattening*) e, somente quando um chunk específico é rejeitado pelo filtro da Epidemic Sound, aplica reescrita eufemística cirúrgica em até 3 níveis mantendo exatamente a mesma voz `es:<uuid>`, gravando o PCM sob o `SHA-256` original e o suavizado.
10. **Arquitetura *Cache-First* com *Lazy MCP Handshake* e Sanitização de Token (`_limpar_token_epidemic`):** na rota `epidemic`, `EpidemicMCPClient` não conecta ansiosamente no início do bloco; a sessão JSON-RPC/HTTP só é aberta no primeiro **`CACHE MISS`** real. Blocos com `100%` dos trechos já presentes em `tts_cache/` são remontados em `< 0.5s` com **zero requisições de rede** (imunes a quedas de internet ou expiração de *Bearer Token* `HTTP 401`). Na leitura de `epidemic_key.txt` (`utf-8-sig`), remove automaticamente BOM UTF-8 (`\ufeff`), aspas e prefixos `"Bearer "` duplicados.

### 4.3. Síntese *Long-Form*: Chunking Semântico, Consistência Vocal e Costura PCM *Gapless*
Modelos autoregressivos *preview* do Gemini Flash TTS podem encerrar streams longos silenciosamente por volta de **50–65 segundos (~100 palavras)** retornando HTTP `200 OK` com `finish_reason: OTHER`, `MAX_TOKENS` ou falsos positivos de `SAFETY`. Para suportar narrações longas (2 a 30+ minutos) sem cortes, sem mudança de personagem entre blocos e sem estalos nas emendas, tanto [gerar_roteiro_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_roteiro_core.pyx) quanto [narrador_cpu_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/narrador_cpu_core.pyx) implementam um pipeline *Long-Form* em cinco camadas:

1. **Chunking Semântico por Fronteira de Frase (`dividir_texto_em_chunks_tts`):**
   * Textos curtos (`<= 85` palavras e `<= 520` caracteres) permanecem em **1 única requisição** (*zero overhead* em Shorts curtos).
   * Roteiros longos são particionados em fronteiras de sentença (`.`, `!`, `?`, `…`), com *fallback* em vírgulas/palavras para períodos sem pontuação e **fusão anti-órfão** (funde o bloco final se tiver `< 20` palavras dentro da margem segura).
2. **Prompt Canônico 100% Idêntico + Ancoragem Determinística (`temperature = 0.35`, `seed = 4242`):**
   * Todos os blocos recebem a estrutura oficial em 3 camadas (`### Audio Profile`, `### Scene`, `### Director's Note` e delimitador rígido `#### TRANSCRIPT`) sem variações por índice (`segment X of Y`) nem instruções burocráticas que diluam a atuação.
   * Configura `safety_settings = BLOCK_NONE` nas 4 categorias padrão (com *fallback* gracioso em HTTP `400 INVALID_ARGUMENT` caso algum endpoint rejeite `seed` ou `safety_settings`), eliminando falsos positivos `FinishReason.SAFETY` em textos românticos/dramáticos.
3. **Execução Estrita no Modelo Selecionado + Auditoria Rígida de `SAFETY`/PCM + Bissecção Dinâmica:**
   * Todos os blocos `1..N` do roteiro executam **estritamente** no modelo escolhido na interface (`gemini-2.5-flash-preview-tts` ou `gemini-3.1-flash-tts-preview`), eliminando mistura de timbres e cobranças inesperadas em dobro (retentando apenas erros transitórios de rede/HTTP `429` com *backoff*).
   * Itera sobre **todos** os `part` de `chunk.parts`, trata qualquer `FinishReason.SAFETY`/`RECITATION`/`PROHIBITED` como corte suspeito e verifica `dur_real_s < max(0.8, palavras * 0.20)` (ou `palavras * 0.30` em `MAX_TOKENS`/`OTHER`).
   * Em caso de corte persistente (`> 40` palavras, profundidade máxima `2`), aciona **bissecção dinâmica** (`dividir_bloco_ao_meio`) no mesmo modelo fixado, preservando na RAM os blocos já concluídos.
4. **Equalização *Active-Speech RMS* + Costura PCM *Gapless* Anti-Click:**
   * Mede o RMS apenas das amostras de fala ativa (`|s| >= 350`, ignorando pausas) do Bloco 1 (`calcular_rms_ativo_pcm`) e equaliza os Blocos `2..N` (`normalizar_rms_pcm`, ganho limitado entre `0.65x` e `1.55x` com limitador de pico em `31500` para **zero clipping digital**).
   * Aplica rampa linear (*fade-in/fade-out*) de **10ms** (`240` amostras a 24 kHz) via `array('h')` com proteção de alinhamento (2 bytes) e *endianness* (`sys.byteorder`), forçando *zero-crossing* e eliminando cliques/estalos nas junções.
   * Insere **220ms** de silêncio PCM puro (`b"\x00"`) entre blocos e empacota todo o buffer sob um único cabeçalho RIFF/WAVE de 44 bytes antes da conversão para `audio_bg.mp3` (ou `.wav` no motor paralelo de *Cortes IA*).
5. **Isolamento *Thread-Safe*:**
   * O núcleo do [narrador_cpu_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/narrador_cpu_core.pyx) mantém implementação autocontida (*Side-Effect Free Module Isolation*) para não importar efeitos colaterais de módulo dentro do `ThreadPoolExecutor`.

### 4.4. Orquestração Multi-Falante Dinâmica (Até 20 Personagens + Narrador Opcional)
Como o parâmetro nativo `MultiSpeakerVoiceConfig` do Gemini impõe um limite rígido de exatamente 2 falantes, o Shorts Factory AI implementa **Síntese Baseada em Turnos (*Turn-Based Dialogue Synthesis*)** com suporte arbitrário a até **20 personagens (`[P1]` a `[P20]`) + `[NARRADOR]` opcional**:

1. **Interface Dinâmica com Rolagem e Nomes Próprios ([PanelFonte.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp)):**
   - Seletor de Modo: `"Narrador + Diálogo (Padrão)"` vs. `"Apenas Diálogo (Sem [NARRADOR])"`.
   - Painel com rolagem (`wxScrolledWindow`) contendo linhas dinâmicas de personagens com tag (`[P1]..[P20]`), nome customizado editável (`txtCharName`), voz, estilo e botão de remoção individual `[-]`.
   - Botão `[+ Adicionar Personagem]` com rotação inteligente de timbres para evitar vozes duplicadas no mesmo bloco.
2. **Gramática do Token Composto Estendido:**
   ```
   config.voz = VozNarr|EstiloNarr[@@NONARR=1]@@P1=Voz1|Estilo1~Nome1@@P2=Voz2|Estilo2~Nome2...@@P20=Voz20|Estilo20~Nome20@@ENGINE=gemini25|gemini31|epidemic
   ```
3. **Fórmula Determinística Universal de Seeds Neurais:**
   Substitui mapas estáticos pela função matemática de preservação:
   $$\text{seed}(falante) = \begin{cases} 4242, & \text{se } falante = \text{NARRADOR} \\ 4242 + i \times 1010, & \text{se } falante = P_i \quad (P_1=5252, P_2=6262, \dots, P_{20}=24442) \end{cases}$$
4. **Máquina de Estados de Pausas Dinâmicas de Conversação (*Dynamic Pacing State Machine*):**
   - Transições de continuidade do mesmo ator: `220ms`
   - Transições entre quaisquer dois personagens ($P_i \leftrightarrow P_j$): `220ms` (ritmo dinâmico de diálogo)
   - Transições entre Narrador e qualquer personagem ($NARRADOR \leftrightarrow P_i$): `340ms` (respiro documental)
5. **Ponte Intermodal com o Storyboard IA ([gerar_imagens_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_imagens_core.pyx)):**
   - O campo `"voice_cast_spec"` no manifesto de storyboard cruza automaticamente os nomes atribuídos às vozes com as fotos de referência do catálogo visual (`C1..C20`), mapeando aliases lexicais (`p1`, `[p1]`, `personagem 1`, `carlos`) sem necessidade de retrabalho manual pelo usuário.

---

## 5. Geração de Roteiro (Fase 1): Cascata 3.x, Google Search e Filtro Anti-Thought

A função `executar_gemini_cpu_diretor()` em `gerar_roteiro_core.pyx` implementa quatro mecanismos de blindagem:

1. **Fila Atualizada de Modelos (`modelos_preferidos`):**
   `['gemini-3.8-flash', 'gemini-3.5-flash-lite', 'gemini-flash-latest', 'gemini-flash-lite-latest', 'gemini-3.1-pro-preview', 'gemma-4-26b-a4b-it']`.
2. **Google Search Grounding com Fallback (`config_search` ➔ `config_json`):**
   Ativa `tools=[{"google_search": {}}]` para permitir *Dynamic Retrieval* sobre fatos recentes. Caso o modelo (ex.: `gemma-4`) ou a chave rejeite a ferramenta, refaz a chamada automaticamente com `response_mime_type="application/json"`.
3. **Plano C — Introspecção Dinâmica (`client.models.list()`):**
   Se todos os modelos da lista padrão falharem, varre a conta do usuário em tempo de execução filtrando endpoints de geração de texto ativos.
4. **Filtro de *Thinking Tokens* (`extrair_texto_sem_thought` e `limpar_roteiro_extraido`):**
   Descarta qualquer parte da resposta marcada com `part.thought == True` e extrai exclusivamente o valor da chave JSON `{"roteiro": "..."}`, impedindo que rascunhos de raciocínio interno (*Chain-of-Thought*) vazem para o arquivo `roteiro_gerado.txt`.

---

## 6. Mapeamento dos Arquivos da Arquitetura

* **[epidemic_mcp_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/epidemic_mcp_core.pyx) & [epidemic_mcp_cli.py](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/epidemic_mcp_cli.py):** Cliente MCP nativo (JSON-RPC 2.0 Streamable HTTP/SSE + `tools/list` Beta-Proof) compartilhado para vozes (`ListVoices`, `ListUserGeneratedVoices`, `Generate/Poll/DownloadVoiceover`) e músicas (`SearchRecordings`, `DownloadRecording`, `Edit/Poll/DownloadRecordingEdit`).
* **[PanelFonte.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.h) & [PanelFonte.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp):** Seletor de motor `choiceMotorTTS` (`Gemini 2.5` padrão / `Gemini 3.1` / `Epidemic Sound MCP`), sincronização dinâmica de vozes/réplicas (`epidemic_voices_cache.txt`), elenco multi-falante 1–3 vozes, duração até `60 min` e serialização `Voz|Estilo@@P1=...@@P2=...@@ENGINE=...`.
* **[PanelMusic.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelMusic.h) & [PanelMusic.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelMusic.cpp):** Seletor de origem (`Biblioteca Local 'musica/'` vs. `Arquivo Local no PC`) + diálogo integrado `EpidemicMusicDialog` para busca e adaptação estrutural (`EditRecording`) de trilhas via MCP.
* **[PanelPreview.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelPreview.h) & [PanelPreview.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelPreview.cpp):** Aba *Editor de Roteiro* com barra rápida `+ [NARRADOR]`, `+ [P1]` e `+ [P2]` (`InserirTagFalante()` via `WriteText()`).
* **[PanelGeral.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.cpp), [ShortFactures.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ShortFactures.cpp), [gui_main.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp) & [TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp):** Persistência SSOT de `google_key.txt` e `epidemic_key.txt`, botão `"Testar MCP"` e seletor de modelo TTS (`Gemini 2.5` / `3.1`) na aba *Cortes IA*.
* **[ScriptGenerator.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ScriptGenerator.cpp) & [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp):** Orquestração C++ das Fases 1 e 2, janela modal `RoteiroDialog` (60s) e sondagem de duração do `audio_bg.mp3`.
* **[gerar_roteiro_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_roteiro_core.pyx):** Motor unificado de roteiro (Fase 1), RAG de títulos (`rag_titles_engine_core`), roteador TTS estrito (`gemini25` / `gemini31` / `epidemic`) com cache SHA-256 `tts_cache/` e alinhamento Whisper (`.srt` / `.ass`).
* **[narrador_cpu_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/narrador_cpu_core.pyx):** Motor paralelo de narração da aba *Cortes IA* com seleção estrita `Gemini 2.5` (padrão) ou `3.1` via `sys.argv[4]`.
