# 🎬 Arquitetura Técnica: Banco de Mídias Pixabay (Two-Stage Retrieval + SigLIP 2 + Cofre Win32 + Cache Persistente)

Este documento descreve a arquitetura ponta a ponta de integração do **Pixabay (Imagens e Vídeos)** como fonte alternativa de mídias no **Shorts Factory AI / Seletor de Conteúdo**, operando em modelo **Two-Stage (*Coarse-to-Fine*)** compilado em Cython ([buscar_midia_pixabay_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/buscar_midia_pixabay_core.pyx)), autenticado via **Windows Credential Manager (`Advapi32!CredReadW`)** ([credential_store_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/credential_store_core.pyx)), orquestrado via `PythonBridge` (`python_embed\python.exe`) e integrado ao motor semântico **SigLIP 2 + MMR** e à padronização de resolução do `ContentEnhancer`.

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Recuperação em 2 Estágios** | **Stage 1 (*Coarse* Pixabay API) + Stage 2 (*Fine* SigLIP 2 + MMR)** | Tags manuais do Pixabay são ruidosas; a API filtra candidatos rapidamente (`per_page=15`, `orientation` em fotos e vídeos, duração mínima), enquanto o **SigLIP 2 (768d)** garante compatibilidade visual–texto real e recorte semântico `[cutStart, cutStart + durCorte]`. |
| **Extração de Temas & Refinamento em Loop** | **SDK `google-genai` (5..15 temas EN) + `--refine-slots` (até 3 rodadas) + Pacing `X-RateLimit-Remaining`** | Extrai `5..15` queries concretas em inglês (com contexto de `roteiro_gerado.txt`); após indexação **100% síncrona (`limite=0`)**, slots abaixo de `minSemanticCosine` (`0.10`) disparam busca cirúrgica `--refine-slots` evitando `tried_queries` e respeitando `X-RateLimit-Remaining`. |
| **Gate *Fail-Closed* & Semântica Soberana** | **`strictSemanticQuality = true` (`0.10`) + Escala `0..10.000`** | Se alguma cena continuar `< 0.10` após as 3 rodadas, **aborta o bloco** em vez de gerar vídeo ruim; na seleção, a semântica (`0..10.000`) domina qualquer penalidade suave de reuso (`-150`/`-300`/`-600`). |
| **Cofre Nativo de Credenciais (Zero CLI Leak)** | **`PanelGeral` (`CredWriteW`) + `credential_store_core.pyx` (`CredReadW`)** | Armazena `SeletorTikTok/pixabay` e `SeletorTikTok/gemini` no **Windows Credential Manager**, evitando *Object Slicing* entre `BlockConfig` e `AppConfig` e eliminando exposição de segredos em `GetCommandLineW`. |
| **Runtime Compilado Cython + `PythonBridge`** | **`buscar_midia_pixabay.py` (stub) ➔ `buscar_midia_pixabay_core.pyd`** | Compilado via [setup.py](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/setup.py) e invocado por `m_bridge.executarScript()` em `python_embed\python.exe`. |
| **Particionamento de Slots no Modo Híbrido** | **Pares (`0, 2, 4...`) para Imagens / Ímpares (`1, 3, 5...`) para Vídeos** | Economiza 50% de buscas/downloads no Modo Híbrido (`tipoMidia == 2`), inclusive quando combinado com Fotos IA (`origemImagens == 1`) + Vídeos Pixabay (`origemVideos == 1`). |
| **Cache Global Particionado + Ledger** | **`pixabay_cache/images\|videos/{horizontal\|vertical}/<id>` + `pixabay_history.txt`** | Download paralelo (`ThreadPoolExecutor`, `.tmp` ➔ `os.replace`) direto no cache global particionado por orientação (com migração automática de arquivos legados), **sem cópias redundantes** em `temp_block_N/`; `MediaScanner::scan(true)` + `ContentEnhancer(..., force=true)` + `mtime` DESC garantem que novos downloads sempre entrem no pool SigLIP 2, competindo com todo o acervo acumulado + `BackgroundTagger` pós-bloco. |
| **Persistência & Padronização FFmpeg** | **`TemplateManager` (`OrigemImagens=0..2`, `OrigemVideos=0..1`) + `ContentEnhancer`** | Preserva a seleção entre sessões/blocos e entrega todas as mídias ao pipeline padrão de resolução (`opcaoResolucao`/`opcaoFormato`) antes do `concat`/`xfade`. |

---

## 2. Diagrama de Fluxo Ponta a Ponta (Two-Stage Pixabay + SigLIP 2)

```mermaid
flowchart TD
    UI["PanelGeral (txtPixabayKey -> CredWriteW 'SeletorTikTok/pixabay')\nPanelFonte (origemImagens=2 / origemVideos=1)"] --> BP["BlockProcessor::processar()\nplanBlockSlots() + escapeJsonUtf8() -> pixabay_*_slots.json"]
    BP -->|"PythonBridge (python_embed) | Pares (img) / Impares (vid)"| PY["buscar_midia_pixabay.py -> buscar_midia_pixabay_core.pyd\n1. CredReadW ('pixabay' & 'gemini' via credential_store)\n2. Cascata Gemini 3.x + Plano C + Anti-Thought (3-5 temas EN)\n3. Pixabay API (per_page=15, orientation + min_dur)"]
    PY --> CACHE{"ID existe em pixabay_cache/.../{orient} ?"}
    CACHE -->|"Sim (Cache Hit - 0 bytes)"| POOL["Aponta caminhoImagens/Videos direto para pixabay_cache/{tipo}/{orient}"]
    CACHE -->|"Nao: consulta pixabay_history.txt"| HIST{"ID ja baixado/movido antes?"}
    HIST -->|"Sim"| SKIP["Pula ID e seleciona proximo inedito"]
    HIST -->|"Nao"| DL["Download paralelo (4 threads, .tmp -> os.replace)\nSalva direto no cache global + pixabay_history.txt"] --> POOL
    POOL --> S2["Stage 2: MediaScanner::scan(true) + ContentEnhancer(force=true, mtime DESC)\nSigLIP 2 ranqueia 100% do cache global (novos + antigos) + MMR -> Render FFmpeg"]
```

---

## 3. Componentes e Testes

* **Configuração, Persistência e UI:** [Models.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/Models.h), [PanelGeral.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.h), [PanelGeral.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelGeral.cpp), [PanelFonte.h](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.h), [PanelFonte.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFonte.cpp), [TemplateManager.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TemplateManager.cpp) e [gui_main.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp).
* **Cofre de Credenciais e Motor Cython:** [credential_store_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/credential_store_core.pyx), [buscar_midia_pixabay_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/buscar_midia_pixabay_core.pyx), [buscar_midia_pixabay.py](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/buscar_midia_pixabay.py) e [setup.py](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/setup.py).
* **Orquestração do Bloco:** [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp).
* **Testes Automatizados (Fora da Distribuição Final):** [tests/test_pixabay_fetcher.py](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/tests/test_pixabay_fetcher.py).
