# Arquitetura de Geração de Thumbnails com RAG Visual

## 1. Objetivo e escopo

Definir um fluxo independente para gerar uma thumbnail por bloco a partir do título e/ou roteiro, de fotos de referência escolhidas pelo usuário e de exemplos visuais recuperados de um índice RAG. A imagem final é uma saída auxiliar do bloco: não substitui cenas, não altera a timeline e não inicia renderização ou publicação.

Esta arquitetura complementa:

- [Arquitetura RAG para geração de títulos](./Arquitetura_rag_geracao_titulos.md), que define perfis isolados e a coleta pública revisável por estratégia.
- [Arquitetura de geração de imagens sintéticas](./Arquitetura_geracao_imagens_sinteticas_ia.md), que define chamadas multimodais ao Gemini, tiers de imagem, fotos de referência e cache.
- [Arquitetura de indexação e seleção de mídia na timeline](./Arquitetura_indexacao_selecao_midia_timeline.md), cujo player central será reutilizado para exibir a imagem resultante.

O documento registra o desenho e a implementação inicial do fluxo. O código agora inclui a geração independente por bloco, recuperação SigLIP 2 por perfil, importação revisável de thumbnails na ETL e uma ação explícita para limpar os dados vetoriais de um perfil. A integração ainda precisa ser compilada no ambiente completo do aplicativo e validada com chamadas reais às APIs.

## 2. Decisões de produto

| Tema | Decisão |
|---|---|
| Ativação | Botão **Thumbnail** no topo de cada bloco, imediatamente ao lado de **Copiar do anterior**. |
| Escopo da ação | Trabalha somente no bloco em que o botão foi acionado; não executa `BlockProcessor`, TTS ou render. |
| Interface | Abre um diálogo modal com configurações e controles de geração/curadoria. |
| Prévia do resultado | A imagem gerada aparece no player central de mídia existente; o diálogo permanece disponível para salvar, regenerar ou cancelar e deve ser posicionado sem ocultar o player. |
| Saída | Arquivo independente, inicialmente `thumbnail.jpg` na pasta do bloco. Não é inserido automaticamente no vídeo. |
| Contexto semântico | O usuário escolhe título, roteiro ou ambos. |
| Texto desenhado | Controle **Com texto / Sem texto**. Com texto, o título é sugerido inicialmente e pode ser editado; o modelo recebe o conteúdo final exato e não deve inventar palavras. |
| Referências | O usuário seleciona fotos próprias para orientar a identidade visual. |
| Exemplos RAG | Thumbnails aprovadas e indexadas por perfil orientam composição/estilo; não são para cópia. |
| Curadoria | Um resultado por solicitação; regenerações são ações explícitas do usuário. |
| Coleta | Sincronização manual e revisão humana de candidatos antes da aplicação ao perfil. |

O formato/proporção e o tier do modelo são selecionáveis na interface. A proporção inicial segue o formato do bloco (`16:9`, `9:16` ou `1:1`), mas pode ser alterada no diálogo. A implementação inicial recupera até cinco imagens RAG e permite até oito fotos de referência; esses limites ainda precisam de avaliação offline.

## 3. Índices vetoriais e isolamento

Cada perfil RAG mantém bases independentes:

1. **Índice textual de títulos:** permanece com o modelo MPNet multilíngue de 768 dimensões especificado na seção 11 da arquitetura de títulos.
2. **Índice visual de thumbnails:** novo artefato separado, organizado por perfil, com embeddings de imagem SigLIP 2 e metadados de proveniência.

Os embeddings não são misturados nem comparados entre modelos/modalidades sem compatibilidade demonstrada. Antes de escolher o encoder de consulta, confirmar que a variante SigLIP 2 usada suporta embeddings de texto e imagem no mesmo espaço vetorial. Se não suportar, escolher outro encoder compatível, versionar o modelo e reindexar explicitamente; não alterar silenciosamente as bases existentes.

O registro visual deve identificar, no mínimo:

- ID do vídeo e ID do canal de origem;
- perfil RAG associado;
- hash SHA-256 do arquivo e referência à imagem persistida;
- modelo/versão de embedding e dimensões;
- data de captura e timestamps de coleta/atualização dos metadados;
- título, duração, formato configurado e métricas públicas necessárias à seleção;
- estado de aprovação e proveniência da importação.

O identificador do perfil deve ser validado como nas bases atuais. Indexação, remoção, cache e reindexação de um perfil não podem alterar outros perfis.

## 4. Coleta e curadoria de thumbnails

### 4.1 Descoberta de vídeos

A coleta será iniciada pelo usuário para as estratégias cadastradas em `database/canais_monitorados.json`. Um canal pode ter várias estratégias com filtros e perfis RAG diferentes. A API é consultada uma vez por canal até o maior limite de vídeos entre elas, e cada estratégia é avaliada isoladamente. Quando estratégias compartilham um perfil, suas thumbnails aprovadas são consolidadas no mesmo índice visual; a interface informa essa consequência antes do cadastro. Reaproveitar a sequência da ETL atual:

1. Ler playlist de uploads com `channels.list` e `playlistItems.list`.
2. Obter títulos, duração e estatísticas com `videos.list`, em lotes de até 50.
3. Atualizar os snapshots locais usados para comparar evolução de visualizações.
4. Avaliar vídeos por estratégia e aplicar os filtros de formato/duração configurados.

Reutilizar os filtros atuais como padrões configuráveis: maturação mínima de 72 horas, baseline mínimo de 10 vídeos maduros, outlier de pelo menos 2× e percentil mínimo de VPD de 75%. Views, VPD, outlier, views/inscritos e engajamento são sinais proxy; a API pública não fornece CTR/AVD de canais terceiros e esses sinais não devem ser rotulados como CTR ou prova de sucesso da thumbnail.

### 4.2 Prévia e aplicação

1. Criar uma prévia temporária dos candidatos com canal, título, URL do vídeo, métricas e thumbnail para inspeção.
2. Mostrar critérios de elegibilidade e rejeição, permitindo desmarcar candidatos.
3. Não alterar o índice visual durante a prévia. Cancelar/fechar descarta a seleção e os arquivos temporários.
4. Ao confirmar, baixar a maior variante de thumbnail disponibilizada para os candidatos selecionados, validar formato/dimensões, calcular SHA-256 e criar embeddings.
5. Deduplicar por hash dentro do perfil e atualizar o índice de forma atômica. Em erro ou cancelamento, restaurar as bases originais.
6. Remover imagens temporárias e candidatos não selecionados; manter no índice somente itens aprovados explicitamente.

A autorização prévia por escrito para baixar/armazenar/processar imagens é requisito de distribuição, não uma suposição inferida da chave da API ou da autorização do dono do canal. A ETL já oferece revisão e aprovação explícitas, mas isso não substitui a validação de que as políticas vigentes cobrem cópia local, embeddings, finalidade, envio de imagens recuperadas ao Gemini e retenção.

## 5. Atualização, retenção e remoção

- Dados obtidos pela YouTube Data API devem seguir os requisitos vigentes de atualização e exclusão. A política geral citada na arquitetura de títulos exige refresh ou exclusão dos dados aplicáveis dentro de 30 dias; a classificação de thumbnails, cópias e embeddings derivados deve ser confirmada antes de definir sua retenção.
- O perfil textual mantém a configuração existente de retenção de 1200 dias para títulos importados pela API. A base visual nova não tem expiração automática implementada; essa diferença não resolve nem substitui a validação das regras aplicáveis a imagens, cópias e embeddings.
- A interface inclui **Limpar embeddings** com confirmação: remove títulos, índice visual, imagens e cache do perfil selecionado; preserva o cadastro do perfil, as fontes monitoradas e o histórico de coleta. A remoção e atualização individual de registros ainda não estão implementadas.
- Se a política exigir exclusão e o dado não tiver sido atualizado/removido em tempo, aplicar uma proteção de segurança para impedir retenção vencida não autorizada.
- Remover um item deve propagar a exclusão para a imagem local, embedding, metadados API, arquivo de índice e entradas de cache associadas. Distinguir conteúdo manual de conteúdo importado.
- Ao sincronizar, atualizar dados e disponibilidade; tratar vídeos apagados, privados ou indisponíveis segundo a política aplicável e remover referências inválidas do índice.
- Preservar apenas o material estritamente necessário e expressamente permitido. A política de retenção de imagens/embeddings não deve ser inferida apenas pela regra de 30 dias dos metadados.

Referência: [YouTube API Services - Developer Policies](https://developers.google.com/youtube/terms/developer-policies).

## 6. Recuperação RAG visual

1. Construir a consulta com o título, roteiro ou ambos, segundo a escolha do usuário. Normalizar o texto sem modificar o conteúdo original do bloco.
2. Gerar um embedding textual compatível com o espaço visual-textual SigLIP 2 escolhido.
3. Buscar candidatos somente no índice visual do perfil selecionado e aplicar os filtros de nicho/formato quando definidos.
4. Recuperar Top-K por similaridade, excluindo arquivos ausentes/inválidos e duplicatas.
5. Manter a seleção, as pontuações e as origens auditáveis para diagnóstico e explicação da geração.
6. Passar ao Gemini somente as imagens recuperadas necessárias para esta geração, nunca o índice vetorial inteiro.

O número K e eventuais limiares de similaridade devem ser definidos por avaliação offline em nichos e formatos representativos. Se não houver resultados válidos, mostrar erro/aviso explícito e pedir ao usuário corrigir o contexto/perfil ou prosseguir sem referências RAG, se essa opção for aprovada para a UX.

## 7. Contrato da chamada de geração ao Gemini

O aplicativo monta as instruções por meio de um template versionado no código. Não há uma chamada adicional de IA para escrever o prompt. O template estabelece a tarefa, o papel de cada entrada, o resultado solicitado e as restrições.

### 7.1 Entradas enviadas

- **Instruções textuais fixas do aplicativo:** criar uma thumbnail clara, legível e coerente com a mensagem; distinguir as fotos do usuário das imagens de inspiração; evitar marcas d'água e não reproduzir uma referência.
- **Título e/ou roteiro:** o contexto selecionado é enviado ao Gemini, limitado a 12.000 caracteres no prompt atual; escolher apenas as fontes necessárias reduz exposição e tokens.
- **Fotos de referência selecionadas pelo usuário:** referências de identidade/aparência; anexar somente as selecionadas para esta geração.
- **Thumbnails recuperadas do RAG:** referências visuais de composição/estilo; anexar apenas o Top-K escolhido, sem vetores ou banco completo.
- **Configuração:** modelo/tier de imagem, proporção e controle com/sem texto.
- **Texto exato da arte, quando habilitado:** título sugerido inicialmente e editável pelo usuário; instruir o modelo a desenhar somente esse conteúdo, sem palavras extras.

As métricas públicas servem à seleção local de candidatos e não precisam ser enviadas ao Gemini, salvo requisito explícito futuro. A API não recebe os embeddings nem o índice vetorial.

### 7.2 Regras de composição do prompt

O template deve:

- identificar separadamente cada foto pessoal e cada imagem RAG, descrevendo seus papéis;
- orientar o uso das fotos pessoais para identidade, sem inventar traços incompatíveis;
- usar RAG apenas como referência geral de linguagem visual, sem copiar composição distintiva, texto, logotipos ou pessoas;
- exigir que a imagem comunique a ideia principal do título/roteiro em leitura rápida;
- dizer explicitamente **não incluir texto legível** no modo Sem texto;
- no modo Com texto, solicitar apenas a frase exata escolhida e proibir palavras adicionais;
- respeitar a proporção configurada e não adicionar marcas d'água, legendas ou elementos de interface;
- pedir uma única imagem final na configuração selecionada.

O template recebe uma versão (`prompt_version`) para que alterações de instrução invalidem corretamente o cache.

## 8. Interface e fluxo do usuário

1. O usuário clica em **Thumbnail** no topo do bloco, ao lado de **Copiar do anterior**.
2. Abre um diálogo modal associado àquele bloco. O diálogo não dispara o processamento completo.
3. O usuário escolhe:
   - perfil RAG;
   - contexto: título, roteiro ou ambos;
   - fotos de referência;
   - modelo de geração;
   - formato/proporção;
   - Com texto ou Sem texto e, se Com texto, revisa/edita o título sugerido.
4. O aplicativo recupera exemplos e envia o prompt multimodal ao Gemini; o diálogo mostra o estado da geração.
5. A imagem gerada é carregada no **player central de mídia** existente para inspeção em tamanho adequado. O diálogo é alinhado à direita da janela principal para reduzir a sobreposição do player e continua com ações de **Salvar**, **Regenerar** e **Cancelar**.
6. **Salvar** grava o resultado atomicamente como `thumbnail.jpg` na pasta do bloco. **Regenerar** inicia outra geração explicitamente. **Cancelar** descarta o candidato não salvo e mantém a thumbnail anterior.

A troca da mídia exibida no player deve ser restaurada para o estado anterior quando o diálogo é cancelado/fechado, caso não haja outro resultado salvo. A exibição não pode alterar a fonte de mídia do render do bloco.

## 9. Persistência, cache e custo

- Salvar a imagem aceita por gravação temporária seguida de substituição atômica de `thumbnail.jpg`; falha não pode corromper uma versão anterior.
- Separar a imagem aceita do cache de candidatos, para que cancelar não sobrescreva o arquivo de saída.
- A chave CAS deve incluir: contexto enviado, perfil, revisão/hash do índice visual, hashes das fotos escolhidas, IDs/hashes das imagens RAG, modelo/tier, proporção, modo/texto exato e `prompt_version`.
- Uma resposta só é cacheável após validação de que contém uma imagem válida e decodificável. Falhas e respostas sem imagem não sobrescrevem cache nem resultado salvo.
- O cache visual fica dentro do diretório do perfil RAG e é removido pela ação **Limpar embeddings**.
- Regenerar reutiliza o cache de uma solicitação idêntica; ainda não há controle para forçar uma nova chamada sem cache.
- Apresentar erro/custo/limites da API de forma explícita; não trocar silenciosamente para outro tier de preço.

## 10. Falhas e comportamento seguro

- Perfil ou índice inexistente, vazio, inválido ou incompatível: bloquear a recuperação e explicar como corrigir; não usar outro perfil automaticamente.
- Nenhum candidato RAG: informar a condição e não fingir que exemplos foram usados.
- Referência local ausente/inválida: informar o item ao usuário; não ignorar silenciosamente fotos que ele selecionou.
- Falha do Gemini, segurança, quota ou resposta sem imagem: preservar thumbnail e cache anteriores e manter a mensagem de erro disponível.
- Cancelamento durante a coleta: interromper entre chamadas/itens e reverter aplicação parcial.
- Nenhuma ação nesta funcionalidade deve iniciar TTS, baixar/transcrever mídia, renderizar vídeo ou alterar storyboard/timeline.

## 11. Validação de aceitação

- O botão aparece em cada bloco, na posição definida, e opera somente no bloco associado.
- O diálogo permite configurar perfil, origem do texto, referências, modelo, proporção e modo de texto.
- O prompt enviado ao Gemini diferencia claramente fotos pessoais, imagens RAG, contexto textual e conteúdo literal opcional.
- O modo sem texto proíbe texto na arte; o modo com texto usa o campo editável exato sem pedir ao modelo que invente palavras.
- A saída aparece no player central sem afetar a mídia usada no render.
- Salvar substitui atomicamente apenas a thumbnail do bloco; cancelar preserva saída e configuração anteriores.
- Índices e caches de perfis são isolados; exclusão remove todas as cópias/embeddings/cache relacionados.
- Coleta exige revisão antes de aplicar, é transacional e respeita retenção autorizada.
- Nenhum erro de API gera fallback silencioso ou resultado falso de sucesso.
- Testes confirmam que a ação não processa áudio, legenda, storyboard, timeline ou vídeo.

## 12. Implementação inicial e pendências

- `gerar_thumbnail_core.pyx` e `gerar_thumbnail.py`: recuperação texto-imagem SigLIP 2, prompt versionado, chamada multimodal ao Gemini, cache por perfil e gravação atômica do resultado.
- `sync_rag_channels_core.pyx` e `TitulosDialog.h`: prévia com thumbnails, checklist de revisão e indexação apenas após confirmação explícita.
- `rag_profiles_core.pyx` e `rag_profiles.py`: limpeza explícita de títulos, índice visual, imagens e cache de um único perfil, preservando o cadastro e o histórico da ETL.
- `BlockEditorPanel.cpp/.h`, `gui_main.cpp` e `PanelPreview.cpp/.h`: botão por bloco, diálogo de geração, prévia no player e salvamento separado do render.
- `setup.py` registra a extensão Cython; os scripts de release existentes copiam os launchers `.py` e binários `.pyd`.
- Validação local inicial: testes de RAG e tradução Cython executam; a compilação C++ e os testes visuais/Gemini ainda dependem do ambiente completo com wxWidgets e credenciais.
- Antes da distribuição, confirmar a autorização escrita e a conformidade da retenção aplicável às thumbnails e derivados. A remoção individual e a atualização de metadados visuais também permanecem pendentes.
