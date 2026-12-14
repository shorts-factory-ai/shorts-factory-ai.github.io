# 🎬 Arquitetura RAG por Canal para Geração de Títulos

Este documento descreve o motor local de geração de metadados do **Seletor de Conteúdo / Shorts Factory AI**. A arquitetura operacional revisada usa **perfis RAG independentes por canal**, selecionados antes de cada execução. A base legada continua disponível para migração; os exemplos e passos universais abaixo são histórico e devem ser lidos junto à seção 11, que registra os contratos atuais.

---

## 1. Decisões Estratégicas Consolidadas

| Parâmetro | Decisão Aprovada | Fundamentação e Racional Técnico |
| :--- | :--- | :--- |
| **Origem dos Títulos (Knowledge Base)** | **Perfil local independente por canal** | Cada execução seleciona um perfil; índice, nicho e formato são isolados. A base legada `database/titulos_canal_sucesso.json` é copiada para o primeiro perfil na migração. |
| **Motor de Busca e Embeddings (implementação atual)** | **MPNet multilíngue — FastEmbed / ONNX** | O indexador e o retriever usam `sentence-transformers/paraphrase-multilingual-mpnet-base-v2` (768 dimensões). Não substituir por BGE-M3 (1024d) sem reindexar todas as entradas do perfil. |
| **LLM para Prompting Estruturado** | **Google Gemini (Família Flash)** | Herdada da arquitetura já em produção em `ShortFactures.cpp` e `diretor_windows_cpu_core.pyx`. Rápida, econômica/gratuita e com compreensão poética e linguística profunda em português. |
| **Autenticação da API** | **Auto-detect (`google_key.txt` / CLI / Env)** | O usuário configura a chave uma única vez na interface (`PanelGeral.cpp`), que grava em `google_key.txt`. O motor reaproveita essa chave automaticamente, sem exigir nova digitação. |
| **Estrutura de Saída Unificada** | **Arquivo Único Híbrido (`titulo_descricao.txt`)** | A **Linha 1** é sempre o Título Campeão (Top 1), seguida da Descrição SEO e de uma seção delimitada com as 4 opções alternativas dos arquétipos virais. 100% legível para humanos e imune a erros no robô de upload. |
| **Cache CAS Anti-Reprocessamento** | **`tts_cache/rag_meta_<sha256>.txt` (texto + perfil + revisão da base)** | A chave inclui o roteiro normalizado, o identificador do perfil e o SHA-256 da base vetorial. Só persiste quando a geração retorna sucesso. |

---

## 2. Diagnóstico do Sistema Atual vs. Nova Solução

### O Problema Atual ([`gerar_metadata_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_metadata_core.pyx))
Atualmente, quando um áudio é extraído do YouTube, o sistema utiliza o pacote instável `g4f` e um prompt genérico de duas linhas:
```python
prompt_meta = (
    f"Analise a seguinte transcrição de um vídeo do YouTube e crie:\n"
    f"1. Um Título chamativo e viral (Clickbait leve) para Shorts/TikTok (máx 60 chars).\n"
    f"2. Uma Descrição otimizada para SEO com 3 a 5 hashtags relevantes.\n"
)
```
* **Consequências**:
  1. A IA gera títulos descritivos ou corporativos (*"Reflexão linda sobre o amor"* ou *"História sobre Roma"*), sem apelo magnético de clique (CTR baixo).
  2. O `g4f` frequentemente quebra por mudanças de scrapers públicos na web.
  3. O fallback ingênuo pega apenas as 7 primeiras palavras da legenda (`texto_base.split()[:7]`).

### A Nova Solução Universal
1. **Recuperação Vetorial Local**: O `fastembed` (BGE-M3) converte a transcrição do áudio em um vetor e localiza os **TOP 5 títulos de maior sucesso do canal** que compartilham do mesmo tema, tom e gatilho emocional.
2. **Geração Estruturada (Gemini Flash)**: Injeta os 5 títulos recuperados em um prompt estruturado baseado em **5 Arquétipos Universais de Copywriting**, gerando o Título Campeão, as 4 Alternativas e a Descrição SEO.

---

## 3. Diagrama da Arquitetura RAG Universal

```mermaid
flowchart TD
    subgraph Entrada ["1. Entrada do Processamento"]
        YT["Link do YouTube / Áudio"] --> Audio["Extração de Áudio (C++)"]
        Audio --> Whisper["Transcrição Whisper (.srt / .ass)"]
    end

    subgraph RAG_Local ["2. Motor RAG 100% Local (rag_titles_engine.py)"]
        Whisper --> Cleaner["Limpeza e Resumo Semântico da Narração"]
        Cleaner --> FastEmbedLocal["FastEmbed (BGE-M3 ONNX na CPU)<br>• Vetor Denso de 1024 Dimensões<br>• Latência: ~100ms (100% Offline)"]
        
        DB[("Base Local de Títulos<br>(titulos_canal_sucesso.json)<br>• Títulos Reais de Qualquer Nicho<br>• Vetores Pré-calculados (1024d)")]
        
        FastEmbedLocal --> CosineSim["Busca Matricial (NumPy Cosine Similarity)"]
        DB --> CosineSim
        
        CosineSim --> TopK["Recupera TOP 5 Títulos com Maior Ressonância Temática"]
    end

    subgraph LLM_Gen ["3. Geração Estruturada Gemini (Padrão ShortFactures)"]
        TopK --> PromptFewShot["Prompt Enriquecido (Few-Shot):<br>• 5 Exemplos Vencedores Injetados<br>• 5 Arquétipos Universais de Copywriting<br>• Schema JSON de Resposta"]
        
        KeySource["Chave Gemini:<br>1. google_key.txt (PanelGeral)<br>2. CLI Arg (ShortFactures)<br>3. GEMINI_API_KEY (Env)"] --> GenAIClient["Cliente google.generativeai"]
        
        PromptFewShot --> GenAIClient
        
        GenAIClient --> CascadeCheck{"Tentativa em Cascata"}
        CascadeCheck -- 1ª Tentativa --> M1["gemini-1.5-flash"]
        CascadeCheck -- Falha/429 --> M2["gemini-2.0-flash"]
        CascadeCheck -- Falha/429 --> M3["gemini-1.5-pro"]
        CascadeCheck -- Falha Total --> DynamicScan["genai.list_models() (Varredura Dinâmica)"]
        
        M1 --> JSONParser["Parser JSON + Validação de Campos"]
        M2 --> JSONParser
        M3 --> JSONParser
        DynamicScan --> JSONParser
        DynamicScan -- Se sem Net/Chave --> FallbackLocal["Fallback Local Inteligente"]
    end

    subgraph Saida ["4. Persistência na Pasta do Bloco"]
        JSONParser --> File["titulo_descricao.txt (Pasta do Bloco)<br>• Linha 1: Título Campeão<br>• Linhas 2+: Descrição SEO e Tags<br>• Rodapé: Opções Alternativas dos Arquétipos"]
        FallbackLocal --> File
        File --> Human["Uso Humano: Visualiza e edita facilmente no Bloco de Notas"]
        File --> Bot["Auto-Uploader: Linha 1 lida como Título sem quebrar"]
    end
```

---

## 4. Os 5 Arquétipos Universais de Copywriting do YouTube

Para que a geração funcione com excelência em **qualquer canal**, os 5 arquétipos foram desenhados com base na psicologia de cliques e retenção universal da internet:

| Arquétipo Universal | Objetivo Psicológico | Exemplo (Romance) | Exemplo (História/Curiosidades) | Exemplo (Finanças/Negócios) |
| :--- | :--- | :--- | :--- | :--- |
| **1. Curiosidade / Revelação** | Cria um vácuo de informação irresistível (*Information Gap*). | *"O silêncio dele(a) tem um recado que você precisa ouvir..."* | *"O segredo perturbador que a NASA nunca revelou."* | *"A tática secreta que os bancos não querem que você use."* |
| **2. O Aviso / Consequência** | Explora a aversão à perda e urgência de proteção. | *"Se você ainda pensa nele(a), ouça isto antes de dormir..."* | *"O erro fatal que destruiu o exército de Napoleão."* | *"Nunca invista nisto antes de ver este vídeo."* |
| **3. A Validação da Dor** | Gera conexão empática instantânea; tira a culpa do espectador. | *"Você não perdeu quem nunca soube te valorizar de verdade."* | *"A dura verdade de por que nos sentimos tão sozinhos hoje."* | *"Por que você trabalha tanto e o dinheiro nunca sobra."* |
| **4. O Gancho Social / Compartilhamento** | Estimula o espectador a enviar para amigos ou parceiro no WhatsApp. | *"Envie para a única pessoa que você nunca quer perder por nada."* | *"Compartilhe com quem ainda acredita nessa mentira histórica."* | *"Mande este vídeo para quem precisa aprender a economizar."* |
| **5. Curto e Cortante (< 45 chars)** | Ideal para miniaturas (Thumbnails) e telas pequenas de smartphone. | *"Dói aceitar, mas era o melhor."* | *"A farsa foi revelada."* | *"O golpe do momento."* |

---

## 5. Especificação do Arquivo de Saída Unificado (`titulo_descricao.txt`)

O arquivo gerado na pasta de cada bloco (`SAIDA/Bloco_XX/titulo_descricao.txt`) foi desenhado para ser o **melhor dos dois mundos**:

### Estrutura do Arquivo:

```text
O silêncio de quem se afastou tem um recado para você...

Uma reflexão especial para acalmar o seu coração hoje e trazer clareza para os seus sentimentos.
Se esta mensagem tocou você, inscreva-se no canal e compartilhe com quem precisa ouvir.

#MensagemDeAmor #AmorProprio #Reflexao #Superacao #Relacionamento

--------------------------------------------------
OPÇÕES ALTERNATIVAS GERADAS PELO RAG:
[Aviso/Consequência]: Se você ainda pensa nele(a), ouça isto antes de dormir...
[Validação da Dor]: Você não perdeu quem nunca soube te valorizar de verdade.
[Gancho Social]: Envie para a única pessoa que você nunca quer perder por nada.
[Curto e Cortante]: Dói aceitar, mas era o melhor a fazer.
```

### Por que esta estrutura é perfeita?
1. **Para Uso Humano (Seu fluxo atual):**
   * Você abre um único arquivo no Bloco de Notas.
   * Já vê o melhor título sugerido logo na primeira linha e a descrição pronta.
   * Se preferir outro ângulo (ex: o gancho social ou o curto), basta recortar a opção desejada lá embaixo e colar na primeira linha.
2. **Para Automações ([`upload_master_lote_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/upload_master_lote_core.pyx) / [`upload_youtube_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/upload_youtube_core.pyx)):**
   * O robô do YouTube lê a **Linha 1** (`linhas[0][:100]`) como o título do vídeo.
   * O robô lê da **Linha 2 em diante** como a descrição do vídeo.
   * O separador `--------------------------------------------------` fica naturalmente inserido no final da descrição no YouTube, servindo como informação adicional sem quebrar nada.

---

## 6. Reuso da Arquitetura do `ShortFactures.cpp` e `diretor_windows_cpu_core.pyx`

O módulo reaproveita exatamente o ecossistema já testado no projeto:

### 6.1. Resolução Automática da Chave API
```python
def obter_gemini_api_key(arg_key=None):
    # 1. Argumento CLI direto (se passado pelo C++)
    if arg_key and arg_key.strip():
        return arg_key.strip()
    
    # 2. Arquivo google_key.txt na pasta raiz do software (salvo por PanelGeral / gui_main)
    caminho_key = os.path.join(os.getcwd(), "google_key.txt")
    if os.path.exists(caminho_key):
        with open(caminho_key, "r", encoding="utf-8") as f:
            k = f.read().strip()
            if k: return k
            
    # 3. Variável de ambiente
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key: return env_key
        
    return None
```

### 6.2. Mecanismo de Cascata e Resiliência
1. **Tentativa Principal (`gemini-1.5-flash`)**: Rápido (< 1.5s) e cota alta.
2. **Fallback em Cascata**: `gemini-2.0-flash` ➔ `gemini-1.5-pro`.
3. **Plano C (Varredura Dinâmica)**: `genai.list_models()` caso o Google atualize os nomes dos modelos.
4. **Formato JSON Estrito**: `GenerationConfig(temperature=0.7, response_mime_type="application/json")`.

---

## 7. Estrutura da Base de Conhecimento Vetorial Local (`titulos_canal_sucesso.json`)

```json
[
  {
    "id": "titulo_001",
    "titulo": "Quando ele(a) se afastar em silêncio, apenas faça isso...",
    "nicho": "romance",
    "arquetipo": "aviso_consequencia",
    "embedding": [0.0234, 0.0891, -0.0124, 0.1102, "... (1024 dimensões BGE-M3) ..."]
  },
  {
    "id": "titulo_002",
    "titulo": "O segredo que Roma escondeu por 2000 anos sobre as legiões.",
    "nicho": "historia",
    "arquetipo": "curiosidade_revelacao",
    "embedding": [-0.0451, 0.0122, 0.0789, -0.0312, "... (1024 dimensões BGE-M3) ..."]
  }
]
```

---

## 8. Guia de Implementação Passo a Passo (Roteiro Operacional de 7 Passos)

Esta seção constitui a esteira técnica sequencial de execução. Cada passo possui seus arquivos envolvidos, código ou comando a executar, e **critério de validação obrigatório** antes de passar ao passo seguinte.

```mermaid
flowchart TD
    P1["Passo 1: Dependências e Self-Healing<br>(fastembed, numpy, google-genai)"] --> P2["Passo 2: Base Vetorial e Script Indexador<br>(database/titulos_canal_sucesso.json)"]
    P2 --> P3["Passo 3: Motor RAG Local BGE-M3<br>(rag_titles_engine.py - Retriever)"]
    P3 --> P4["Passo 4: Cliente Gemini Flash em Cascata<br>(rag_titles_engine.py - Generator)"]
    P4 --> P5["Passo 5: Prompting Few-Shot e 5 Arquétipos<br>(rag_titles_engine.py - Formatter)"]
    P5 --> P6["Passo 6: Integração no Backend Cython<br>(gerar_metadata_core.pyx)"]
    P6 --> P7["Passo 7: Compilação e Validação Ponta a Ponta<br>(setup.py / BlockProcessor)"]
    P7 --> P8["Passo 8: Interface Gráfica de Gestão e Indexação<br>(PanelGeral.cpp / TitulosDialog)"]
```

---

### 🔹 PASSO 1: Preparação do Ambiente e Auto-Instalação (Self-Healing)

* **Objetivo**: Garantir que as bibliotecas necessárias para o RAG local e a chamada de LLM estejam instaladas no Python 3.11 do projeto sem intervenção manual do usuário final.
* **Bibliotecas Requeridas**:
  1. `fastembed`: Executa o BGE-M3 quantizado em ONNX na CPU sem exigir o PyTorch.
  2. `numpy`: Realiza o produto escalar matricial da similaridade de cosseno.
  3. `google-generativeai`: SDK oficial do Google Gemini herdado de `diretor_windows_cpu_core.pyx`.
* **Mecanismo Self-Healing**:
  Em `rag_titles_engine.py`, implementar no topo:
  ```python
  import sys, os, subprocess

  def garantir_dependencias():
      pacotes_faltantes = []
      try:
          import fastembed
      except ImportError:
          pacotes_faltantes.append("fastembed")
      try:
          import numpy
      except ImportError:
          pacotes_faltantes.append("numpy")
      try:
          import google.generativeai
      except ImportError:
          pacotes_faltantes.append("google-generativeai")

      if pacotes_faltantes:
          print(f">> [RAG] Instalando dependencias necessarias: {', '.join(pacotes_faltantes)}...")
          subprocess.check_call([sys.executable, "-m", "pip", "install", *pacotes_faltantes])
  ```
* **Critério de Validação do Passo 1**:
  Executar via terminal:
  ```powershell
  python -c "import fastembed, numpy, google.generativeai; print('Dependencias OK!')"
  ```
  Se retornar `Dependencias OK!`, o passo está concluído.

---

### 🔹 PASSO 2: Estrutura da Base de Dados e Script Indexador de Títulos

* **Objetivo**: Criar a pasta `database/` e um utilitário reutilizável que recebe títulos em texto puro e gera o arquivo vetorial `titulos_canal_sucesso.json` pré-computado com o BGE-M3.
* **Arquivos a Criar**:
  1. `database/titulos_canal_sucesso.json`: Arquivo inicial com a semente de títulos validados do canal.
  2. `indexar_titulos.py`: Script autônomo para facilitar ao usuário adicionar novos títulos no futuro.
* **Lógica do `indexar_titulos.py`**:
  ```python
  from fastembed import TextEmbedding
  import json, os

  def indexar_lista_titulos(titulos_raw, caminho_saida="database/titulos_canal_sucesso.json"):
      print(">> [INDEXADOR] Carregando modelo BGE-M3 (FastEmbed ONNX)...")
      model = TextEmbedding(model_name="BAAI/bge-m3")
      
      textos = [item["titulo"] for item in titulos_raw]
      print(f">> [INDEXADOR] Gerando embeddings para {len(textos)} títulos...")
      embeddings = list(model.embed(textos))
      
      banco = []
      for i, item in enumerate(titulos_raw):
          banco.append({
              "id": f"tit_{i+1:03d}",
              "titulo": item["titulo"],
              "nicho": item.get("nicho", "geral"),
              "arquetipo": item.get("arquetipo", "curiosidade_revelacao"),
              "embedding": embeddings[i].tolist() # Vetor de 1024 dimensões
          })
          
      os.makedirs(os.path.dirname(caminho_saida), exist_ok=True)
      with open(caminho_saida, "w", encoding="utf-8") as f:
          json.dump(banco, f, ensure_ascii=False, indent=2)
      print(f">> [INDEXADOR] Base salva com sucesso em: {caminho_saida}")
  ```
* **Critério de Validação do Passo 2**:
  Executar o indexador com uma semente de 10 a 20 títulos e verificar se `titulos_canal_sucesso.json` foi criado contendo arrays numéricos com tamanho 1024 (`len(item['embedding']) == 1024`).

---

### 🔹 PASSO 3: Construção do Motor de Busca Semântica Local (`rag_titles_engine.py`)

* **Objetivo**: Desenvolver a classe `LocalTitleRetriever` responsável por converter a transcrição da narração em vetor e localizar os TOP 5 títulos em milissegundos na CPU.
* **Código a Implementar**:
  ```python
  import numpy as np
  from fastembed import TextEmbedding
  import json, os

  class LocalTitleRetriever:
      _instancia_modelo = None

      def __init__(self, db_path="database/titulos_canal_sucesso.json"):
          self.db_path = db_path
          self.titulos = []
          self.matriz_embeddings = None
          self._carregar_base()
          
      def _carregar_base(self):
          if os.path.exists(self.db_path):
              with open(self.db_path, "r", encoding="utf-8") as f:
                  self.titulos = json.load(f)
              if self.titulos:
                  self.matriz_embeddings = np.array([t["embedding"] for t in self.titulos], dtype=np.float32)
                  # Normalizacao para garantir produto escalar identico a similaridade de cosseno
                  normas = np.linalg.norm(self.matriz_embeddings, axis=1, keepdims=True)
                  self.matriz_embeddings = self.matriz_embeddings / np.maximum(normas, 1e-12)

      @classmethod
      def get_model(cls):
          if cls._instancia_modelo is None:
              cls._instancia_modelo = TextEmbedding(model_name="BAAI/bge-m3")
          return cls._instancia_modelo

      def buscar_similares(self, texto_narracao, top_k=5):
          if self.matriz_embeddings is None or len(self.titulos) == 0:
              return []

          model = self.get_model()
          # Resume/corta texto da narracao para os primeiros 1000 caracteres (essencia do hook)
          texto_query = texto_narracao[:1000].strip()
          vetor_query = list(model.embed([texto_query]))[0]
          vetor_query = vetor_query / max(np.linalg.norm(vetor_query), 1e-12)

          # Similaridade de Cosseno em lote via Produto Escalar NumPy
          scores = np.dot(self.matriz_embeddings, vetor_query)
          indices_ordenados = np.argsort(scores)[::-1][:top_k]

          resultados = []
          for idx in indices_ordenados:
              item = self.titulos[idx]
              resultados.append({
                  "titulo": item["titulo"],
                  "nicho": item.get("nicho", "geral"),
                  "score": float(scores[idx])
              })
          return resultados
  ```
* **Critério de Validação do Passo 3**:
  Executar um teste unitário passando uma frase e verificar se o método retorna uma lista de 5 títulos ordenados por `score` decrescente em menos de 200ms na CPU.

---

### 🔹 PASSO 4: Cliente Gemini Flash com Fallback em Cascata

* **Objetivo**: Criar a classe `GeminiTitleGenerator` em `rag_titles_engine.py`, herdando a lógica de resiliência e leitura de `google_key.txt` de `ShortFactures.cpp` e `diretor_windows_cpu_core.pyx`.
* **Código a Implementar**:
  ```python
  import google.generativeai as genai

  class GeminiTitleGenerator:
      def __init__(self, api_key=None):
          self.api_key = self._resolver_api_key(api_key)
          if self.api_key:
              genai.configure(api_key=self.api_key)

      def _resolver_api_key(self, arg_key):
          if arg_key and arg_key.strip():
              return arg_key.strip()
          caminho_txt = os.path.join(os.getcwd(), "google_key.txt")
          if os.path.exists(caminho_txt):
              with open(caminho_txt, "r", encoding="utf-8") as f:
                  k = f.read().strip()
                  if k: return k
          env_k = os.environ.get("GEMINI_API_KEY", "").strip()
          if env_k: return env_k
          return None

      def gerar_com_cascata(self, prompt_texto):
          if not self.api_key:
              return None

          modelos_preferidos = [
              'gemini-1.5-flash',
              'gemini-1.5-flash-latest',
              'gemini-2.0-flash',
              'gemini-1.5-pro'
          ]
          
          config = genai.types.GenerationConfig(
              temperature=0.7,
              response_mime_type="application/json"
          )

          for model_name in modelos_preferidos:
              try:
                  modelo = genai.GenerativeModel(model_name, generation_config=config)
                  resp = modelo.generate_content(prompt_texto)
                  if resp and resp.text:
                      return resp.text
              except Exception as e:
                  print(f"   -> [AVISO] Modelo {model_name} falhou: {e}. Tentando proximo...")

          # Plano C: Varredura Dinâmica
          try:
              modelos_vivos = [m.name.replace('models/', '') for m in genai.list_models() if 'generateContent' in m.supported_generation_methods]
              for modelo_vivo in modelos_vivos:
                  if modelo_vivo in modelos_preferidos: continue
                  try:
                      modelo = genai.GenerativeModel(modelo_vivo, generation_config=config)
                      resp = modelo.generate_content(prompt_texto)
                      if resp and resp.text: return resp.text
                  except: continue
          except:
              pass

          return None
  ```
* **Critério de Validação do Passo 4**:
  Chamar `gerar_com_cascata` com um prompt simples e verificar se a API do Gemini responde com uma string JSON válida.

---

### 🔹 PASSO 5: Engenharia do Prompt Few-Shot com 5 Arquétipos e Formatação Unificada

* **Objetivo**: Estruturar o montador de prompt que une os títulos recuperados pelo RAG, as regras dos 5 arquétipos universais e a função de gravação do arquivo unificado `titulo_descricao.txt`.
* **Código a Implementar**:
  ```python
  import re, json

  def montar_prompt_few_shot(texto_narracao, titulos_recuperados):
      exemplos_str = "\n".join([f"- {t['titulo']}" for t in titulos_recuperados])
      
      prompt = f"""
  Você é um especialista em Copywriting Viral para YouTube Shorts e TikTok.
  Sua tarefa é analisar a transcrição do áudio e gerar títulos irresistíveis e uma descrição de alto CTR.

  TÍTULOS DE MAIOR SUCESSO DO CANAL PARA VOCÊ SE INSPIRAR NO ESTILO:
  {exemplos_str}

  REGRAS OBRIGATÓRIAS:
  1. Gere EXATAMENTE 5 títulos baseados nos 5 arquétipos universais:
     - curiosidade_revelacao (Vácuo de informação, quebra de padrão)
     - aviso_consequencia (Urgência calma, alerta para o espectador)
     - validacao_dor (Empatia, alívio emocional, tira a culpa)
     - gancho_social (Incentivo direto para compartilhar no WhatsApp)
     - curto_cortante (Máximo 40 caracteres, direto e impactante)
  2. Escolha o melhor título entre os 5 para ser o "titulo_campeao".
  3. Cada título DEVE ter no máximo 60 caracteres.
  4. Crie uma descrição envolvente para SEO com 3 a 5 hashtags relevantes.

  TRANSCRIÇÃO DO VÍDEO:
  \"\"\"{texto_narracao[:2500]}\"\"\"

  Retorne OBRIGATORIAMENTE um JSON no formato:
  {{
    "titulo_campeao": "Texto do melhor título aqui",
    "arquetipo_campeao": "curiosidade_revelacao",
    "outras_opcoes": [
      {{"arquetipo": "aviso_consequencia", "titulo": "..."}},
      {{"arquetipo": "validacao_dor", "titulo": "..."}},
      {{"arquetipo": "gancho_social", "titulo": "..."}},
      {{"arquetipo": "curto_cortante", "titulo": "..."}}
    ],
    "descricao": "Texto da descrição aqui",
    "hashtags": ["#Tag1", "#Tag2", "#Tag3"]
  }}
  """
      return prompt

  def formatar_arquivo_saida(dados_json):
      titulo = dados_json.get("titulo_campeao", "").strip()
      descricao = dados_json.get("descricao", "").strip()
      tags = " ".join(dados_json.get("hashtags", []))
      
      linhas = [titulo, "", descricao, tags, "", "--------------------------------------------------", "OPÇÕES ALTERNATIVAS GERADAS PELO RAG:"]
      for op in dados_json.get("outras_opcoes", []):
          arq_nome = op.get("arquetipo", "").replace("_", " ").title()
          linhas.append(f"[{arq_nome}]: {op.get('titulo', '')}")
          
      return "\n".join(linhas)
  ```
* **Critério de Validação do Passo 5**:
  Simular uma resposta JSON e verificar se `formatar_arquivo_saida` gera exatamente a estrutura aprovada com a Linha 1 sendo o título e as opções no rodapé.

---

### 🔹 PASSO 6: Integração no Backend Cython ([`gerar_metadata_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_metadata_core.pyx))

* **Objetivo**: Substituir o antigo `g4f` e as duas linhas genéricas em `gerar_metadata_core.pyx` pela chamada orquestrada ao novo `rag_titles_engine.py`.
* **Modificação Principal**:
  ```python
  # Importa o motor RAG moderno
  from rag_titles_engine import processar_metadados_com_rag

  def gerar_metadata(caminho_legenda, pasta_destino):
      print(">> Python: Lendo legenda para gerar Metadados via RAG (BGE-M3 + Gemini)...")
      texto_base = limpar_srt(caminho_legenda)
      if not texto_base:
          print(">> Python: Legenda vazia ou invalida.")
          return

      # Executa pipeline completo do RAG
      sucesso, conteudo_formatado = processar_metadados_com_rag(texto_base)
      
      caminho_saida = os.path.join(pasta_destino, "titulo_descricao.txt")
      with open(caminho_saida, "w", encoding="utf-8") as f:
          f.write(conteudo_formatado)
          
      print(f">> Python: Metadados RAG salvos com sucesso em: {caminho_saida}")
  ```
* **Critério de Validação do Passo 6**:
  Executar via CLI `python gerar_metadata.py caminho/legenda.srt pasta/` e validar se o arquivo `titulo_descricao.txt` é gerado sem erros de importação ou execução.

---

### 🔹 PASSO 7: Compilação Cython, Build Incremental e Teste Ponta a Ponta

* **Objetivo**: Compilar o módulo Cython para binário `.pyd` (Python 3.11) e validar no fluxo real do software.
* **Comandos de Compilação**:
  No terminal do projeto (usando o compilador MinGW do MSYS2 já configurado):
  ```powershell
  python setup.py build_ext --inplace --compiler=mingw32
  ```
* **Teste no Fluxo Real do `BlockProcessor.cpp`**:
  1. Abrir o `seletortiktok` ou rodar um bloco de teste via linha de comando.
  2. Verificar se o `BlockProcessor.cpp` chama `gerar_metadata.py` para o bloco.
  3. Inspecionar o arquivo gerado em `SAIDA/Bloco_01/titulo_descricao.txt`:
     * **Linha 1**: Deve conter um título viral de até 60 caracteres.
     * **Linhas 2+**: Deve conter a descrição e hashtags.
     * **Rodapé**: Deve conter o separador `---` e as 4 opções alternativas listadas.
* **Critério de Validação do Passo 7**:
  O arquivo gerado passa perfeitamente tanto no teste de leitura humana quanto na função `read_metadata` do `upload_youtube_core.pyx`.

---

### 🔹 PASSO 8: Interface Gráfica de Gestão e Indexação de Títulos Virais (`PanelGeral.cpp` e `TitulosDialog`)

* **Objetivo**: Integrar na GUI principal (`PanelGeral.cpp`) um botão de acesso a uma janela modal (`TitulosDialog`), permitindo ao usuário visualizar, colar ou editar os títulos de sucesso do seu canal e disparar a vetorização automática com feedback visual.
* **Arquivos Envolvidos**:
  1. `PanelGeral.cpp` e `PanelGeral.h`: Adicionar o botão `btnGerenciarTitulos` na seção de inteligência artificial.
  2. `TitulosDialog.h`: Criação da classe de diálogo wxWidgets contendo:
     - Área de texto multilinhas (`wxTextCtrl`) com scroll para listar os títulos atuais ou colar novos (um por linha).
     - Contador dinâmico de títulos detectados.
     - Botão **"Salvar e Vetorizar Base"** (`btnIndexar`).
     - Feedback de status com `wxBusyCursor` e diálogo de sucesso.
  3. `indexar_titulos.py`: Utilitário atualizado para suportar execução silenciosa recebendo um arquivo de texto com títulos simples e gerando os vetores no `database/titulos_canal_sucesso.json`.
* **Comunicação C++ / Python**:
  O botão "Salvar e Vetorizar" salva o texto digitado em um arquivo temporário `database/temp_titulos.txt` e dispara:
  ```powershell
  python indexar_titulos.py database/temp_titulos.txt database/titulos_canal_sucesso.json
  ```
  Ao término, exibe uma mensagem nativa de sucesso:
  > *"Sucesso! X títulos foram vetorizados e atualizados no motor RAG do canal."*
* **Critério de Validação do Passo 8**:
  1. Abrir o software ou compilar a GUI com `g++`.
  2. Clicar no botão "Gerenciar Títulos Virais do Canal".
  3. Colar 3 títulos de teste, clicar em "Salvar e Vetorizar" e confirmar a mensagem de sucesso.
  4. Inspecionar `database/titulos_canal_sucesso.json` e verificar se os novos títulos e seus vetores foram gravados corretamente.

---

## 9. Checklist de Conclusão da Implementação

- [x] **Passo 1 Concluído**: Dependências instaladas (`fastembed`, `numpy`, `google-generativeai`) e self-healing ativo em `rag_titles_engine.py`.
- [x] **Passo 2 Concluído**: `database/titulos_canal_sucesso.json` criado com 20 títulos e vetores pré-computados via `indexar_titulos.py`.
- [x] **Passo 3 Concluído**: `LocalTitleRetriever` testado e recuperando títulos com alta coerência semântica na CPU.
- [x] **Passo 4 Concluído**: `GeminiTitleGenerator` testado com leitura automática de `google_key.txt` e fallback em cascata.
- [x] **Passo 5 Concluído**: Prompt Few-Shot gerando os 5 arquétipos em JSON validado e formatador universal testado.
- [x] **Passo 6 Concluído**: `gerar_metadata_core.pyx` refatorado e limpo de `g4f`.
- [x] **Passo 7 Concluído**: Cython compilado via `setup.py`, testado com sucesso via CLI e validado com o uploader do YouTube.
- [x] **Passo 8 Concluído**: Interface gráfica (`PanelGeral.cpp` / `TitulosDialog`) implementada e permitindo indexação visual de títulos.

---

## 10. Integração na Fase 2 de Roteiro IA e Cache CAS (`SHA-256`)

Além do fluxo de transcrição externa ([`gerar_metadata_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_metadata_core.pyx)), o motor [`rag_titles_engine_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/rag_titles_engine_core.pyx) é invocado diretamente na Fase 2 de [`gerar_roteiro_core.pyx`](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_roteiro_core.pyx) com **Armazenamento Endereçado por Conteúdo (*Content-Addressable Storage — CAS*)**:

1. **Normalização Multi-Falante:** Remove prefixos de elenco (`[NARRADOR]:`, `[P1]:..[P20]:`) via `limpar_tags_falante_para_rag(roteiro)`.
2. **Assinatura Criptográfica:** Calcula `hash_rag = SHA-256(texto_rag_limpo)` e verifica `tts_cache/rag_meta_<hash_rag>.txt` (diretório preservado entre retomadas pelo `BlockProcessor.cpp`).
3. **Curto-Circuito (`CACHE HIT`):** Se o roteiro não sofreu alterações, restaura `titulo_descricao.txt` em **~1ms**, com **0 MB de alocação do `BGE-M3`** e **$0.00 de consumo no Gemini**.
4. **Invalidação Automática e Guarda de Qualidade (`CACHE MISS`):** Qualquer edição de palavra no roteiro altera o `SHA-256` e dispara nova inferência RAG + Gemini; o resultado só é gravado em `tts_cache/` se `sucesso_rag == True` (impedindo que fallbacks offline contaminem o cache).

---

## 11. Arquitetura Operacional Revisada: Perfis por Canal e Geração Isolada

Esta seção substitui as premissas de base única e de BGE-M3 descritas nos passos históricos anteriores.

### 11.1 Perfis RAG locais

- `database/rag_profiles.tsv` é o catálogo local com colunas `id`, `name`, `niche` e `format`, separadas por tabulação.
- Cada perfil usa exclusivamente `database/rag_profiles/<id>.json`. O identificador é validado e não pode conter caminhos ou separadores.
- A lógica de perfis e ETL fica em `rag_profiles_core.pyx` e `sync_rag_channels_core.pyx`; os `.py` correspondentes são launchers para os módulos compilados. Ambos estão registrados no `setup.py`, e os builds de release já compilam `.pyx` e copiam os launchers `.py` e binários `.pyd`.
- No primeiro uso, `rag_profiles.py ensure` copia `database/titulos_canal_sucesso.json` para `canal_inicial.json` e registra o perfil **Canal inicial (migrado)**. A base original não é modificada.
- Perfis novos são criados pela interface de gestão de títulos. A indexação de um perfil não grava em outra base.
- `format` aceita `any`, `shorts` ou `long`; o perfil `any` não impõe filtro de formato. `niche` identifica o canal e filtra os exemplos compatíveis.
- O pipeline completo, a pré-visualização que processa um bloco e a ação **Gerar título** solicitam o perfil antes da operação. Bases ausentes, vazias ou sem embeddings válidos bloqueiam a geração; não existe troca silenciosa para outra base.

O motor e o indexador atuais usam `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`, via FastEmbed. A base legada contém vetores desse modelo, com 768 dimensões. O BGE-M3/1024d citado em trechos históricos não é compatível: mudança de modelo exige reindexação explícita e teste de todos os perfis.

### 11.2 Ação independente “Gerar título”

O botão opera apenas no bloco associado ao editor ativo:

1. Seleciona o roteiro já salvo (`roteiro_gerado.txt`) ou, se ausente, uma legenda existente (`legenda.ass`/`legenda.srt`).
2. Permite escolher um perfil RAG para aquela tentativa, sem alterar o perfil dos outros blocos.
3. Chama `gerar_metadata.py` diretamente com o perfil e `--force`; não chama `BlockProcessor::processar`, nem baixa/transcreve mídia, gera TTS, renderiza ou une vídeos.
4. Grava primeiro em arquivo temporário. Só substitui `titulo_descricao.txt` após retorno validado do RAG. Falha ou resposta de fallback mantém o metadado anterior e não altera o cache.
5. Se o título fizer parte de pixels já renderizados (por exemplo, intro de texto), atualizar o `.txt` não muda o vídeo; renderizar de novo é uma ação distinta.

### 11.3 Cache por perfil e segurança de reprocessamento

A chave CAS de metadados é formada por:

```text
SHA256(texto normalizado + profile_id + SHA256(base vetorial do perfil))
```

Assim, trocar o canal ou editar/reindexar títulos invalida somente o cache correspondente. A ação manual ignora leitura do cache para forçar uma nova chamada; após sucesso, atualiza atomicamente a entrada daquela chave. O pipeline comum pode reutilizar essa entrada. Resultados de fallback não são persistidos no cache.

O caminho de regeneração manual não enumera blocos nem altera áudio, vídeo, legendas ou caches de mídia. A escolha de fonte/destino é limitada a `temp_block_<índice>`; a interface bloqueia a ação durante processamento ativo. A operação não reprocessa outros arquivos.

### 11.4 Alimentação ETL pública (fase opcional, sob demanda)

A coleta é uma fase separada do núcleo RAG e não é requisito para gerar títulos. O fluxo é manual e iniciado em **Gerenciador de Títulos > Configurar fontes ETL** ou **Sincronizar canais**. A tela permite cadastrar/remover estratégias de canais públicos, editar os critérios de cada estratégia e vinculá-la a um perfil RAG; não é necessário editar JSON. OAuth/YouTube Analytics, agendamento e `yt-dlp` como fallback ficam fora.

`database/canais_monitorados.json` é mantido pelo aplicativo. Cada registro é uma estratégia de coleta independente associada a um canal; o mesmo `channel_id` pode aparecer em vários registros:

```json
{
  "channels": [
    {
      "registration_id": "c0b9a2c9b8354e4eb9e6d9c35db823c2",
      "registration_name": "Flexível",
      "channel_id": "UCxxxxxxxxxxxxxxxxxxxxxx",
      "rag_profile_id": "romance_shorts",
      "niche": "romance",
      "format": "shorts",
      "max_videos": 100,
      "min_age_hours": 72,
      "minimum_baseline_videos": 10,
      "min_views": 0,
      "min_outlier_score": 2.0,
      "min_vpd_percentile": 0.75,
      "min_duration_seconds": 0,
      "max_duration_seconds": 180,
      "custom_duration_range": true
    }
  ]
}
```

`registration_id` é a identidade estável usada para editar ou remover uma estratégia específica. `registration_name` é o rótulo apresentado na interface (por exemplo, “Flexível” ou “Rígido”). Na migração, registros antigos sem esses campos recebem IDs e nomes automaticamente, preservando canal, perfil e filtros. Cadastros antigos ainda podem ser endereçados por `channel_id` enquanto houver apenas um; quando houver vários, as operações exigem o ID da estratégia para evitar alterações ambíguas.

Uma estratégia pode compartilhar o mesmo `rag_profile_id` com outras. Nesse caso, títulos e thumbnails aprovados são consolidados nos mesmos índices RAG; a interface avisa antes de criar o cadastro. Para comparar critérios sem misturar exemplos, cada estratégia deve usar um perfil diferente. Durante a sincronização, a API é consultada uma vez por canal até o maior limite de vídeos configurado entre suas estratégias; depois, cada conjunto de critérios é aplicado independentemente. Os snapshots de métricas também são gravados uma vez por vídeo e não carregam nicho/formato de uma estratégia específica.

`format` é configuração fornecida pelo usuário, não prova do formato real do vídeo. Shorts podem ter até três minutos e a classificação do YouTube também depende de proporção/data; a Data API não fornece todas essas informações para inferência confiável. A implementação usa duração como filtro (até 180s para perfil `shorts`; para `long`, mínimo padrão de 8 minutos). Pelo item **Configurar fontes ETL > Editar critérios de coleta**, o usuário configura por estratégia a quantidade de uploads recentes a consultar (1–1.000, padrão 100), a faixa de duração em minutos, idade mínima (padrão 72 horas), outlier mínimo (padrão 2×) e percentil mínimo de VPD (padrão 75). Uma faixa como 3–5 minutos substitui o mínimo padrão de oito minutos para aquela estratégia; o limite de 180 segundos de Shorts continua sendo aplicado.

Configurações antigas sem esses campos mantêm os padrões. A opção de duração máxima vazia significa sem limite (exceto o teto de Shorts). O resumo informa quantos vídeos foram consultados/avaliados, os critérios usados, o corte de VPD calculado e as rejeições. Cada vídeo é contabilizado apenas no primeiro critério de rejeição, portanto as categorias não mostram todas as condições que um mesmo vídeo poderia falhar.

Configure e teste a chave da YouTube Data API na aba **Geral > Chaves de API**. A chave é guardada no Windows Credential Manager; não é passada em argumentos de processo nem escrita em arquivo de texto. O coletor lê a playlist de uploads de `channels.list`, usa `playlistItems.list` para IDs e `videos.list` em lotes de até 50. A quota atual publicada pelo Google informa que `channels.list`, `playlistItems.list` e `videos.list` custam 1 unidade por chamada; `search.list` tem bucket próprio de 100 chamadas por dia e custa 1 unidade por chamada. Cem vídeos por canal normalmente exigem uma chamada de canal, duas páginas de playlist e duas chamadas de vídeos, se os dados estiverem completos; aumentar o limite de vídeos aumenta as páginas e chamadas necessárias.

O SQLite `database/monitoramento_yt.db` guarda snapshots para medir crescimento entre coletas. A coleta cria uma prévia temporária e não altera perfis RAG. O usuário revisa títulos e métricas públicas, desmarca os itens que não quer e confirma a aplicação; cancelar ou fechar a revisão não modifica nenhum perfil. Antes de aplicar, o sistema verifica que os perfis não mudaram desde a prévia. Títulos manuais e duplicatas existentes são preservados, sem substituição automática. Métricas ausentes ficam nulas. Outlier Score, VPD, views/inscritos e engajamento são sinais proxy; não demonstram CTR ou retenção.

A coleta e a vetorização da seleção rodam em processo separado da janela e exibem o progresso por canal/estratégia. O usuário pode cancelar durante a coleta; o cancelamento é verificado entre chamadas e registros, e o processo é interrompido se uma chamada de rede não retornar. Na vetorização/aplicação, o cancelamento aguarda a reversão dos perfis originais. A aplicação não interrompe o processo abruptamente: em falha ou cancelamento, as bases afetadas são restauradas.

Na CLI, `python sync_rag_channels.py --prepare database/youtube_candidates.json` prepara a prévia e `--apply <prévia> --selection <arquivo-de-IDs>` aplica somente a seleção explícita. Sem argumentos, o comando apenas prepara a prévia. A interface cria e remove os arquivos temporários ao fechar a revisão.

Os dados da API são limitados a 30 dias no histórico local; entradas de título originadas pela Data API também expiram na leitura do perfil após esse prazo. Uma sincronização posterior atualiza snapshots. Antes de distribuir a coleta, revisar as políticas vigentes de armazenamento, atualização, exclusão e controle do usuário.

Para fontes públicas, `search.list` não é necessário. A Data API não expõe CTR/AVD de canais de terceiros. Analytics de canais próprios exige consentimento OAuth e é uma extensão futura separada.

### 11.5 Validação obrigatória

- Dois perfis com títulos/vetores diferentes nunca compartilham recuperação, atualização de índice ou cache.
- Perfil ausente/vazio e formato/nicho sem títulos compatíveis geram erro explícito.
- A migração mantém o JSON legado intacto.
- “Gerar título” afeta somente o bloco ativo, permite escolher outro RAG e preserva o arquivo anterior se o Gemini retornar falha/fallback.
- Cache hit só ocorre para o mesmo texto, perfil e hash da base; regeneração manual força nova geração e grava cache apenas após sucesso.
- Testes automatizados cobrem migração e isolamento de perfis, validação por nicho/formato, cache sem base válida, expiração, ranking por coorte madura, métricas ausentes, deduplicação simulada, retenção SQLite e preservação de métricas ao reindexar.
- Não habilitar score híbrido fixo até comparar offline a qualidade semântica/Top-K por nicho e formato.

### Referências de políticas e APIs

- [Quota da YouTube Data API](https://developers.google.com/youtube/data/determine_quota_cost)
- [Métricas da YouTube Analytics API](https://developers.google.com/youtube/analytics/metrics)
- [Políticas para clientes da YouTube API](https://developers.google.com/youtube/terms/developer-policies)
- [Classificação de Shorts de até três minutos](https://support.google.com/youtube/answer/15424877)
- [SDKs oficiais Gemini e bibliotecas legadas](https://ai.google.dev/gemini-api/docs/libraries)
