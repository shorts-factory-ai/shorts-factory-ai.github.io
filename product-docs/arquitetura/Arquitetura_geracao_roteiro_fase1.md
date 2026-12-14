# 📝 Arquitetura Técnica: Geração e Ingestão de Roteiro (Fase 1) — Fluxo Bimodal (Cascata Gemini 3.x vs. Editor de Roteiro Local), Google Search Grounding, Filtro Anti-Thought e Entrega para TTS

Este documento detalha exclusivamente a arquitetura da **Fase 1 (Geração/Ingestão, Sanitização, Curadoria e Entrega do Roteiro Textual)** do **Shorts Factory AI / Seletor de Conteúdo**, cobrindo todo o trajeto do dado desde os controles da interface gráfica C++ (`PanelFonte.cpp`, `BlockEditorPanel.cpp`, `PanelPreview.cpp` e `PanelGeral.cpp`) até a gravação final do arquivo `roteiro_gerado.txt` que alimenta a síntese de voz neural (Fase 2).

---

## 1. Visão Geral do Subsistema Bimodal de Roteiro

O objetivo da Fase 1 é produzir o arquivo `temp_block_N/roteiro_gerado.txt` contendo um **roteiro de locução pronto para fala**, permitindo dois modos de operação selecionáveis pelo usuário em `choiceOrigemRoteiroIA` (`"Origem do Roteiro:"` em `PanelFonte.cpp`):

* **Caminho 1A — `Gerar Roteiro (IA)` (`origemRoteiroIA == 0`):** Transforma um **Tema** livre digitado pelo usuário em um roteiro estruturado segundo a fórmula **AIDA** (*Atenção, Interesse, Desejo, Ação*), adaptado ao tom emocional da **Personalidade da Voz** escolhida, fundamentado em fatos reais da web quando necessário (*Google Search Grounding*) e 100% livre de artefatos de formatação ou vazamentos de raciocínio interno (*Chain-of-Thought*).
* **Caminho 1B — `Adicionar Local (Editor de Roteiro)` (`origemRoteiroIA == 1`):** Permite que o usuário utilize um roteiro externo próprio sem acionar a API de geração de texto do Gemini. Ao selecionar essa opção, a interface oculta os campos de tema/duração e **muda automaticamente da aba `"Player de Midia"` para a aba `"Editor de Roteiro"`**, focando o cursor na caixa de texto onde o usuário cola ou digita o roteiro que alimentará diretamente a voz TTS.

### Pilares Arquiteturais da Fase 1:
1. **Ingestão Bimodal Desacoplada (*Dual-Source Script Ingestion*):** Tanto o gerador LLM (Caminho 1A) quanto o Editor de Roteiro Local (Caminho 1B) convergem para o mesmo contrato de saída (`temp_block_N/roteiro_gerado.txt`), alimentando a Fase 2 (RAG de Títulos + Gemini Flash TTS + Whisper) sem duplicação de pipeline.
2. **Navegação Contextual Automática (*Contextual UI Navigation*):** Quando o usuário escolhe `"Adicionar Local (Editor de Roteiro)"`, o callback encadeado `onSelectRoteiroLocal` (`PanelFonte` ➔ `BlockEditorPanel` ➔ `SeletorFrame`) seleciona automaticamente a aba `"Editor de Roteiro"` no `PanelPreview` e posiciona o foco do teclado (`SetFocus()`).
3. **Sincronia Semântica Texto-Voz e Elenco Dinâmico de até 20 Personagens:** A configuração do elenco (`Voz|Estilo[@@NONARR=1]@@P1=Voz1|Estilo1~Nome1...@@P20=...@@ENGINE=...`) é desempacotada antes da Fase 1. O motor aceita de 1 a 20 atores dramáticos (`[P1]` a `[P20]`) mais o `[NARRADOR]` opcional (até 21 papéis), condicionando o modelo LLM com os nomes próprios declarados (`~Nome`), gênero vocal e estilo interpretativo de cada um.
4. **Aterramento Dinâmico na Web (*Google Search Grounding*):** Permite que temas sobre notícias recentes ou eventos da semana sejam pesquisados automaticamente no índice do Google antes da redação do roteiro.
5. **Alta Disponibilidade de Modelos (*Cascata 3.x + Plano C Dinâmico*):** Impede paradas por erro `404 NOT_FOUND` (descontinuação de modelos) ou `429 RESOURCE_EXHAUSTED` (limite de cota por minuto).
6. **Blindagem Dupla Anti-Thought (*CoT Filtering*):** Garante que o monólogo interno em inglês de modelos de raciocínio (*Reasoning Models*) seja descartado tanto no nível de protocolo do SDK quanto no nível léxico/JSON.
7. **Curadoria *Human-in-the-Loop* Não-Bloqueante (`RoteiroDialog`):** No modo IA (`origemRoteiroIA == 0`), permite revisão, edição manual ou regeneração do roteiro com aprovação automática por *timeout* (60s). No modo Local (`origemRoteiroIA == 1`), faz *bypass* direto para a Fase 2, pois o roteiro já foi inserido pelo usuário no `Editor de Roteiro`.
8. **Dimensionamento Adaptativo do Orçamento de Turnos (*Adaptive Turn-Budget Scaling*):** Quando a densidade de falantes por minuto é alta ($\frac{\text{palavras\_alvo}}{\text{total\_papéis}} < 35$), o gerador instrui 1 a 2 frases diretas por turno; em elencos menores, orienta 2 a 4 frases, evitando estouros da duração estipulada do bloco.
9. **Modo Puro Diálogo Sem Narrador (`@@NONARR=1`):** Permite que o roteiro seja 100% dramático/conversacional entre os personagens, proibindo voz em off/narrador no prompt da IA e redirecionando falas não tagueadas para o ator `P1`.

---

## 2. Diagrama de Sequência e Fluxo de Dados (Interface ➔ Arquivo Final para TTS)

```mermaid
flowchart TD
    subgraph UI ["1. Entrada na Interface Gráfica (C++)"]
        PF["PanelFonte.cpp<br/>• choiceOrigemRoteiroIA ('Gerar Roteiro (IA)' vs 'Adicionar Local')<br/>• txtTemaIA ('Tema do Vídeo') & spinDurMinIA ('Duração Min')<br/>• choiceVozIA + choiceEstiloVozIA ('Voz|Personalidade')"]
        AUTO_TAB["Callback onSelectRoteiroLocal()<br/>PanelFonte ➔ BlockEditorPanel ➔ SeletorFrame<br/>• Muda notebookPreview: 'Player de Midia' (0) ➔ 'Editor de Roteiro' (1)<br/>• Foca cursor em txtRoteiroEditor->SetFocus()"]
        EDITOR["PanelPreview.cpp (Aba 'Editor de Roteiro')<br/>• txtRoteiroEditor (Texto digitado/colado pelo usuário)<br/>• Capturado em config.roteiroLocal"]
        PG["PanelGeral.cpp<br/>• txtGeminiKey ➔ Salva google_key.txt<br/>• choiceIdioma ('pt' / 'en' / 'es')"]
    end

    subgraph CPP_ORCH ["2. Ponte e Roteamento de Fase 1 (C++)"]
        BP["BlockProcessor::processar()<br/>• Cria diretório isolado temp_block_N<br/>• Instancia ScriptGenerator"]
        DECISION{"config.origemRoteiroIA == 1 ?"}
        BYPASS["Caminho 1B: Injeção Local Direta (ScriptGenerator.cpp)<br/>• Bypass completo da Fase 1 (Zero chamadas Gemini Texto)<br/>• Bypass do modal RoteiroDialog<br/>• Grava config.roteiroLocal direto em temp_block_N/roteiro_gerado.txt"]
        SG1["Caminho 1A: Geração IA (ScriptGenerator.cpp)<br/>• Empacota 18 argumentos CLI (arg[18] = '1')<br/>• Invoca PythonBridge ➔ gerar_roteiro.py"]
    end

    subgraph PY_FASE1 ["3. Motor de Geração de Roteiro IA (gerar_roteiro_core.pyx - Apenas Caminho 1A)"]
        PREP["Preparação de Contexto<br/>• Separa voz_raw e estilo_escolhido<br/>• Calcula palavras_alvo = int(durMin * 130)<br/>• Constrói Prompt AIDA + Contrato JSON {'roteiro': '...'}"]
        
        subgraph ENGINE ["executar_gemini_cpu_diretor()"]
            KEY["carregar_chave_gemini_painel()<br/>• Lê GEMINI_API_KEY ou google_key.txt"]
            PLANO_AB["Plano A/B: Fila de Modelos 3.x & Gemma 4<br/>1. gemini-3.8-flash<br/>2. gemini-3.5-flash-lite<br/>3. gemini-flash-latest / lite-latest<br/>4. gemini-3.1-pro-preview<br/>5. gemma-4-26b-a4b-it"]
            SEARCH["1ª Tentativa por Modelo: config_search<br/>• tools=[{'google_search': {}}]<br/>(Dynamic Retrieval na Web)"]
            JSON_FB["Fallback Imediato por Modelo: config_json<br/>• response_mime_type='application/json'<br/>(Se modelo/chave recusar tool de busca)"]
            PLANO_C["Plano C: Introspecção Dinâmica<br/>• client.models.list()<br/>• Filtra modelos de texto vivos na conta"]
        end

        subgraph SHIELD ["Blindagem Dupla Anti-Thought"]
            COT1["Nível 1: extrair_texto_sem_thought()<br/>• Ignora parts com getattr(part, 'thought', False) == True"]
            COT2["Nível 2: limpar_roteiro_extraido()<br/>• Extrai chave JSON 'roteiro'<br/>• Fallback: Remove linhas CoT (* Role, contagens 1..N)"]
        end

        SAVE1["Persistência Inicial (IA)<br/>• Grava texto limpo em temp_block_N/roteiro_gerado.txt<br/>• Encerra processo Python da Fase 1"]
    end

    subgraph HITL ["4. Curadoria Humana e Entrega Unificada para o TTS (Fase 2)"]
        DLG["RoteiroDialog (Apenas Caminho 1A)<br/>• Cronômetro regressivo de 60s<br/>• [Aprovar Agora] / [Editar (Pausar)] / [Regenerar] / [Cancelar]"]
        WRITE_FINAL["Arquivo Final Entregue: temp_block_N/roteiro_gerado.txt"]
        TTS_IN["Entrada da Fase 2 (gerar_roteiro_core.pyx - arg[18] = '2')<br/>• Lê roteiro_gerado.txt (UTF-8 com fallback Latin-1)<br/>• Entrega variável 'roteiro' ao RAG e ao Gemini Flash TTS"]
    end

    PF -- "Selecionou 'Adicionar Local'" --> AUTO_TAB
    AUTO_TAB --> EDITOR
    PF --> BP
    EDITOR --> BP
    PG --> BP
    BP --> DECISION
    DECISION -- "Sim (1 - Adicionar Local)" --> BYPASS
    DECISION -- "Não (0 - Gerar Roteiro IA)" --> SG1
    BYPASS --> WRITE_FINAL
    SG1 --> PREP
    PREP --> KEY
    KEY --> PLANO_AB
    PLANO_AB --> SEARCH
    SEARCH -- "Erro Tool/400" --> JSON_FB
    PLANO_AB -- "Todos Falharam" --> PLANO_C
    SEARCH -- "Sucesso" --> COT1
    JSON_FB -- "Sucesso" --> COT1
    PLANO_C -- "Sucesso" --> COT1
    COT1 --> COT2
    COT2 --> SAVE1
    SAVE1 --> DLG
    DLG -- "Botão Regenerar (ID_RETRY_SCRIPT)" --> SG1
    DLG -- "Aprovado (wxID_OK ou Timeout 60s)" --> WRITE_FINAL
    WRITE_FINAL --> TTS_IN
```

---

## 3. Camada 1: Coleta na Interface, Troca Automática de Aba e Empacotamento C++

### 3.1. Origem dos Parâmetros (`PanelFonte.cpp`, `PanelPreview.cpp` e `PanelGeral.cpp`)
Quando o usuário seleciona `"IA (Gerar Roteiro + TTS)"` no seletor `choiceAudio` (índice `1` na GUI, convertido para `config.opAudio = 2`), os seguintes controles determinam a origem e as propriedades do roteiro:

| Variável em `AppConfig` / `BlockConfig` | Controle de Origem na GUI | Papel na Fase 1 |
| :--- | :--- | :--- |
| **`origemRoteiroIA`** | `choiceOrigemRoteiroIA` (`PanelFonte.cpp`) | `0` = `"Gerar Roteiro (IA)"`; `1` = `"Adicionar Local (Editor de Roteiro)"`. |
| **`roteiroLocal`** | `txtRoteiroEditor` (`PanelPreview.cpp`) | Texto digitado ou colado na aba `"Editor de Roteiro"` (usado quando `origemRoteiroIA == 1`). |
| **`temaIA`** (`sys.argv[1]`) | `txtTemaIA` (`PanelFonte.cpp`) | Assunto central do vídeo (visível apenas quando `origemRoteiroIA == 0`). |
| **`durMin`** (`sys.argv[2]`) | `spinDurMinIA` (`PanelFonte.cpp`) | Duração desejada em minutos (`0.5` a `10.0`, visível apenas quando `origemRoteiroIA == 0`). |
| **`voz`** (`sys.argv[4]`) | `choiceVozIA` + `choiceEstiloVozIA` (`PanelFonte.cpp`) | Token composto `"Voz\|Personalidade"` (ex.: `"Kore\|Voz Apaixonada / Emocional"`), ativo em ambos os modos. |
| **`idioma`** (`sys.argv[10]`) | `choiceIdioma` (`PanelGeral.cpp`) | Código do idioma (`"pt"`, `"en"` ou `"es"`). |

### 3.2. Troca Automática para a Aba `"Editor de Roteiro"` (`onSelectRoteiroLocal`)
Ao selecionar `"Adicionar Local (Editor de Roteiro)"` (`selection == 1`) em `PanelFonte.cpp`:
1. `UpdateOrigemRoteiroIAPanels(1)` oculta `lblTemaIA`, `txtTemaIA`, `lblDurMinIA` e `spinDurMinIA`, exibindo a instrução `lblInfoRoteiroLocal`.
2. O callback `onSelectRoteiroLocal()` é disparado de `PanelFonte` para `BlockEditorPanel` e recebido por `SeletorFrame` ([gui_main.cpp, Linhas 249–257](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gui_main.cpp#L249-L257)), que executa:
   ```cpp
   m_panelPreview->GetNotebook()->SetSelection(1); // Alterna de "Player de Midia" (0) para "Editor de Roteiro" (1)
   m_panelPreview->SetRoteiroStatus(wxString::FromUTF8("Modo Local: Digite ou cole o roteiro acima"));
   m_panelPreview->GetRoteiroEditor()->SetFocus();
   ```

### 3.3. Roteamento Bimodal em `ScriptGenerator.cpp`
Em `ScriptGenerator::generate()` ([ScriptGenerator.cpp, Linhas 62–118](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/ScriptGenerator.cpp#L62-L118)):
* **Se `appConfig.origemRoteiroIA == 1` (Caminho 1B — Roteiro Local do Editor):**
  O C++ valida que `appConfig.roteiroLocal` não está vazio, grava o texto diretamente em `temp_block_N/roteiro_gerado.txt` (em UTF-8 binário) e dispara imediatamente a **Fase 2** (`argsFase2.push_back("2")`), sem nenhuma chamada à API de geração de texto do Gemini e sem abrir o modal `RoteiroDialog`:
  ```cpp
  if (appConfig.origemRoteiroIA == 1) {
      wxString txtTrim = wxString::FromUTF8(appConfig.roteiroLocal).Trim(true).Trim(false);
      if (txtTrim.IsEmpty()) {
          throw std::runtime_error("O Editor de Roteiro esta vazio! Digite ou cole o roteiro na aba 'Editor de Roteiro'.");
      }
      std::ofstream outFile(roteiroPath, std::ios::binary);
      outFile << std::string(txtTrim.ToUTF8());
      outFile.close();

      std::vector<std::string> argsFase2 = argsRoteiro;
      argsFase2.push_back(std::to_string(appConfig.opcaoFormato == 1 ? 1920 : 1080));
      argsFase2.push_back(std::to_string(appConfig.opcaoFormato == 1 ? 1080 : (appConfig.opcaoFormato == 3 ? 1080 : 1920)));
      argsFase2.push_back("2");
      pythonBridge.executarScript("gerar_roteiro.py", argsFase2, "Geracao de Audio e Legendas");
      return true;
  }
  ```
* **Se `appConfig.origemRoteiroIA == 0` (Caminho 1A — Geração com IA):**
  O C++ monta o vetor `argsFase1` com a flag `"1"` na posição final (`sys.argv[18]`) e invoca `gerar_roteiro.py` para geração via Gemini.

---

## 4. Camada 2: Engenharia de Prompt AIDA e Densidade Léxica (Caminho 1A)

Ao iniciar `gerar_conteudo()` em [gerar_roteiro_core.pyx (Linhas 505–539)](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_roteiro_core.pyx#L505-L539) com `fase == 1`:

1. **Desempacotamento Antecipado da Personalidade:**
   ```python
   voz_raw = voz if voz else "Achird"
   estilo_escolhido = "Documentário Dinâmico"
   if "|" in voz_raw:
       voz_raw, estilo_escolhido = voz_raw.split("|", 1)
   ```
   Extrair `estilo_escolhido` antes da Fase 1 garante coerência entre **o que está escrito** e **como será falado**.

2. **Cálculo de Densidade Léxica por Minuto:**
   $$\text{Palavras Alvo} = \lfloor \text{duracao\_minutos} \times 130 \rfloor$$

3. **Prompt Estruturado com Contrato JSON:**
   Solicita ao modelo um roteiro estruturado pela fórmula **AIDA**, no idioma selecionado e com retorno obrigatório em JSON `{"roteiro": "texto completo da locucao aqui"}`.

### 4.2. Condicionamento Multi-Personagem Dinâmico (1 a 20 Atores + Narrador Opcional)
Quando `multi_falante_ativo == True`, o motor monta a lista de papéis ativos:
- Identifica nomes customizados atribuídos na interface (ex.: `Elena`, `Detetive Marcos`).
- Mapeia o gênero vocal de cada voz (Gemini ou Epidemic Sound).
- Aplica a diretriz de **Puro Diálogo** quando `incluir_narrador == False` (`@@NONARR=1`), instruindo:
  `"Escreva um roteiro dramático PURAMENTE EM DIÁLOGO entre os personagens (N atores), SEM VOZ EM OFF/NARRADOR..."`
- Aplica a diretriz de **Orçamento Adaptativo de Turnos**:
  - Se $\frac{\text{palavras\_alvo}}{\text{papéis}} < 35$: *"Escreva de 1 a 2 frases diretas por turno..."*
  - Se $\frac{\text{palavras\_alvo}}{\text{papéis}} \ge 35$: *"Escreva de 2 a 4 frases naturais por turno..."*
- Injeta a barra rápida de inserção de tags em `PanelPreview` e `ScriptGenerator` (`+ [NARRADOR]`, `+ [P1]`, `+ [P2]` e seletor `[P1..P20]` com `+ Inserir`).

---

## 5. Camada 3: Motor de Inferência — Cascata 3.x, Google Search e Plano C (Caminho 1A)

A função `executar_gemini_cpu_diretor(prompt_completo)` ([gerar_roteiro_core.pyx, Linhas 135–224](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_roteiro_core.pyx#L135-L224)) executa uma estratégia de alta disponibilidade em três níveis usando o SDK oficial `google-genai`:

1. **Plano A/B — Hierarquia de Modelos Ativos (Geração 3.x & Gemma 4):**
   `gemini-3.8-flash` ➔ `gemini-3.5-flash-lite` ➔ `gemini-flash-latest` ➔ `gemini-flash-lite-latest` ➔ `gemini-3.1-pro-preview` ➔ `gemma-4-26b-a4b-it`.
2. **Google Search Grounding (`Dynamic Retrieval`) com Fallback Transparente:**
   Tenta primeiro `tools=[{"google_search": {}}]` e faz fallback automático para `response_mime_type="application/json"` caso o modelo não suporte a tool de busca.
3. **Plano C — Introspecção Dinâmica de Modelos (`client.models.list()`):**
   Descobre modelos geradores de texto ativos na chave do usuário caso toda a lista estática falhe.

---

## 6. Camada 4: Blindagem Dupla Anti-Thought (*CoT Leakage Prevention*)

1. **Barreira 1 — Filtro de Protocolo no SDK (`extrair_texto_sem_thought`, Linhas 68–83):**
   Inspeciona `response.candidates[0].content.parts` e ignora qualquer `Part` marcado com `getattr(part, "thought", False) == True`.
2. **Barreira 2 — Extrator JSON e Sanitizador Léxico (`limpar_roteiro_extraido`, Linhas 85–133):**
   Extrai exclusivamente o valor da chave `"roteiro"` do objeto JSON ou remove linhas de planejamento interno (*Chain-of-Thought*).

---

## 7. Camada 5: Curadoria *Human-in-the-Loop* e Entrega Final para o TTS

1. **No Caminho 1A (`Gerar Roteiro (IA)`):**
   * O texto gerado pelo Gemini é gravado em `temp_block_N/roteiro_gerado.txt` e exibido na janela modal `RoteiroDialog` (cronômetro regressivo de 60s com opções *Aprovar Agora*, *Editar (Pausar)*, *Regenerar* e *Reprovar*).
   * Ao aprovar, o conteúdo revisado sobrescreve `temp_block_N/roteiro_gerado.txt`.
2. **No Caminho 1B (`Adicionar Local (Editor de Roteiro)`):**
   * O texto digitado ou colado pelo usuário na aba **`Editor de Roteiro`** (`txtRoteiroEditor` em `PanelPreview.cpp`) é gravado diretamente pelo `ScriptGenerator.cpp` em `temp_block_N/roteiro_gerado.txt`.
3. **Entrega Unificada para a Fase 2 (Leitura pelo TTS em [gerar_roteiro_core.pyx, Linhas 563–577](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_roteiro_core.pyx#L563-L577)):**
   O `ScriptGenerator.cpp` invoca `gerar_roteiro.py` passando `"2"` como último argumento (`Fase 2`). O Python lê `temp_block_N/roteiro_gerado.txt` (com leitura primária em `UTF-8` e fallback automático para `Latin-1`), carregando a string `roteiro` que alimenta simultaneamente o **Motor RAG de Títulos** e o **Gemini Flash TTS** para a síntese do arquivo `audio_bg.mp3`.
