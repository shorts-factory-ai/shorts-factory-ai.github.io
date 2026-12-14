# 🎬 Arquitetura Técnica: Motor Parallax 3D Sub-Pixel (DIBR), Câmera em Segunda Passagem e ONNX Runtime

Este documento descreve a arquitetura ponta a ponta do subsistema de **Síntese de Movimento 2.5D/3D Baseada em Profundidade Monocular (*Depth-Image-Based Rendering — DIBR*)** do **Shorts Factory AI / Seletor de Conteúdo** (`appConfig.parallax == true`), abrangendo a interface de controle em `wxWidgets` ([PanelFilters.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelFilters.cpp) e [PanelPreview.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/PanelPreview.cpp)), o planejador de especificações e cache determinístico em C++17 ([TimelineBuilder.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/TimelineBuilder.cpp), [BlockProcessor.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/BlockProcessor.cpp), [FilterGraph.cpp](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/FilterGraph.cpp)) e o núcleo compilado em Cython ([gerar_parallax_core.pyx](file:///C:/Users/Jacson/Documents/Repositorios/seletortiktok/gerar_parallax_core.pyx)).

---

## 1. Visão Geral e Decisões Arquiteturais

| Componente | Padrão / Tecnologia Adotada | Fundamentação Técnica |
| :--- | :--- | :--- |
| **Estimativa de Profundidade IA** | **`Depth-Anything-V2-Small` (`ViT-S` DINOv2 + DPT, `518×518`)** | Melhor equilíbrio mundial entre nitidez de contornos finos (cabelos, óculos, silhuetas) e latência em CPU, evitando bordas borradas do legado *MiDaS* e o peso proibitivo (~1B params) do *Depth Pro*. |
| **Motor de Inferência + Mirror Próprio** | **ONNX Runtime (`FP32` / `FP16`) via Mirror `models-v1` ➔ Fallback HF / PyTorch** | Prioriza o pacote imutável próprio `depth_anything_v2_onnx_v1.zip` (`onnx/model.onnx` FP32 pré-validado com `SHA-256` e proteção *Zip Slip* via `--pack-mirror` no CI/CD), com ajuste automático `ORT_ENABLE_BASIC` para grafos `FP16` (evitando o bug `SimplifiedLayerNormFusion` em CPU) e fallback PyTorch. |
| **Parallax 3D e Movimento de Câmera em Etapas Separadas** | **Campo de disparidade subpixel no vídeo-base; homografia uniforme da câmera em uma segunda passagem `cv2.remap` (`float32`)** | O vídeo-base é calculado somente com profundidade e estilo 3D. Depois de codificado, a câmera aplica zoom/pan isotrópicos ao quadro completo, sem consultar ou alterar o mapa de profundidade. Evita que a panorâmica modifique o campo de disparidade; a segunda passagem acrescenta uma decodificação, interpolação e codificação. |
| **Proteção Facial Rosto-Rígido (*Face Shield 3D*)** | **`FaceShieldDetector` (`YuNet ONNX 227 KB` / Fallback *Haar*) + Planarização Bilateral `94%` + Escudo de Silhueta** | Detecta rostos em `< 8ms` na CPU (invariante à resolução via *downscale* `max 640px`), amostra $d_k^*$ nos 5 *landmarks* anatômicos (olhos/nariz/boca), intersecta a elipse craniana rotacionada com a borda do `Depth-Anything-V2` (*Bilateral Depth-Affinity Gate*, zero bolha de fundo), expande o halo externo proporcionalmente à `amplitude` e nivela `94%` do gradiente interno ($\nabla D_c \approx 0$), eliminando cisalhamento ocular e efeito "Pinóquio" preservando 100% do 3D cabeça vs. cenário. |
| **Proteção de Silhueta Global (*Anti-Rubber-Sheet*)** | ***Foreground Halo Dilation* (`cv2.dilate`) + `GaussianBlur` + Plano Zero (`0.45`)** | Expandir morfologicamente a máscara de primeiro plano alguns pixels sobre o fundo antes da suavização evita rasgos em silhuetas não-faciais, enquanto o Plano Zero (`depth - 0.45`) move frente e fundo em sentidos opostos. |
| **Overscan Matemático Anti-Borda** | **Fator Dinâmico $Z_{\min} = 1 + 2.25 \cdot \max(\Delta x/W, \Delta y/H)$** | Reserva margem de segurança para as coordenadas $(map\_x, map\_y)$ do remapeamento de profundidade; bordas residuais são limitadas com `BORDER_REPLICATE`. A amplitude máxima foi ampliada para 100, então a margem e os testes anti-foldover também são avaliados nesse limite. |
| ***Early Downsampling* + `EXIF Transpose`** | **Pré-escalonamento `LANCZOS` (`cover` / `contain`) antes da IA e do Warp** | Fotos locais de 24 MP (`4000×6000`) são corrigidas via tag EXIF `0x0112` e reduzidas para a resolução exata do projeto (`720p` / `1080p` / `4K`, dimensões pares) antes do loop de frames, acelerando a CPU em até **10x**. |
| **Compatibilidade com `Blur Background`** | **Modo `fit_mode = "contain"` + Passagem `( !isVideo \|\| isParallax )`** | Em projetos verticais `9:16` com *Fundo Desfocado* ativo sobre fotos horizontais `16:9`, preserva o aspecto `16:9` integral animado em 3D no centro sobreposto à moldura desfocada do `FilterGraph`. |
| **Curadoria por Imagem na Timeline** | **`Ver Parallax` + `Refazer Parallax` + override por caminho normalizado e ocorrência** | `Ver Parallax` reproduz a especificação efetiva (override salvo ou configuração global); `Refazer Parallax` permite escolher amplitude, estilo 3D e proteção facial somente para a imagem selecionada. O override persiste no bloco e prevalece na renderização seguinte; câmera e zoom continuam globais. |
| **Cache CAS Elástico + *Lazy Init*** | **Assinatura de bloco `vis_v2`; C++ `cache_par_v2_<fnv8>_...` (saída final por câmera) ➔ Python `par3d_base_<geom16>_<dur>ms.mp4` (sem câmera) + `cache_depth_<sha16>.png`** | `vis_v2` invalida blocos completos renderizados pelo fluxo anterior. O cache-base usa `SHA-256` dos bytes reais da imagem e inclui amplitude, estilo, resolução, `fit_mode` e proteção facial, mas exclui movimento e escala da câmera. Assim, variantes de câmera reutilizam o mesmo parallax-base; a chave C++ versionada e específica por movimento guarda saídas finais distintas. O cache-base reutiliza durações próximas ou aplica **Retime Elástico `setpts`** em variações de $\pm 25\%$ e mantém o ***Lazy Init*** do `DepthEngine`. |
| **Codificação de Estúdio Sem Macroblocos** | **Pipe `stdin` `rawvideo BGR24` ➔ `FFmpeg libx264 CRF 18` + `os.replace`** | Substitui o encoder legado `mp4v` (MPEG-4 Part 2) por H.264 de alta fidelidade em escrita atômica (`.tmp.mp4` ➔ `.mp4`), preservando sombras e gradientes escuros. |

---

## 2. Diagrama de Fluxo Ponta a Ponta

```mermaid
flowchart TD
    subgraph UI_LAYER["1. Interface e Persistencia (PanelFilters.cpp, PanelPreview.cpp & TemplateManager.cpp)"]
        PF["Aba Filtros\n• Efeito Parallax (chkParallax)\n• Intensidade (5..100) + Estilo 3D (0..4)\n• Proteger Rostos 3D (chkParallaxFaceProtect, padrao ON)\n• Movimentos de Camera (ZoomIn/Out/Pan/PingPong + Escala Zoom)"]
        TM["TemplateManager\n• Salva Parallax, IntensidadeParallax, ParallaxMode e ParallaxFaceProtect\n• templates.ini + autosave_sessao.ini"]
        CUR["Filmstrip de Imagens\n• Ver Parallax: reproduz especificacao efetiva\n• Refazer Parallax: amplitude + estilo + protecao\n• Override por imagem/ocorrencia no bloco"]
        PF --> TM
        PF --> CUR
    end

    subgraph CPP_ORCH["2. Planejamento e Cache Nivel 2 (TimelineBuilder.cpp)"]
        SPEC["TimelineBuilder::buildParallaxSpec()\n• Resolve valores globais + override por caminho/ocorrencia\n• Override substitui amplitude, estilo e protecao; camMove/zoomScale permanecem globais\n• Define targetW x targetH e fitMode (cover vs contain)\n• Cache FNV-1a inclui imagem, duracao, parametros e _fp2 quando protegido"]
        C_VID{"Cache C++ Hit?\ncache_par_v2_<stem>_<fnv8>_..._c<move>_z<zoom>.mp4"}
        BATCH["Manifesto 11 Colunas (parallax_batch_list.txt)\ninput|output|dur|amp|style3d|camMove|zoomScale|w|h|fitMode|faceProtect"]
        SPEC --> C_VID
        C_VID -->|"Sim (0ms)"| READY["Copia p/ vid_par_N.mp4"]
        C_VID -->|"Nao"| BATCH
    end

    subgraph PY_CORE["3. Nucleo Cython Sub-Pixel + CAS (gerar_parallax_core.pyx)"]
        C_CAS{"Cache CAS do parallax-base?\nparallax_cache/par3d_base_<geom16>_<dur>ms.mp4\n(chave sem camera; copia <=60ms | Retime +-25%)"}
        LAZY["Lazy Init: DepthEngine()\n• So carrega ONNX/PyTorch na RAM se houver Miss"]
        PREP["preparar_imagem_trabalho()\n• ImageOps.exif_transpose()\n• Resize/Crop LANCZOS p/ dimensoes pares"]
        C_DEP{"Cache CAS Depth Hit?\nparallax_cache/cache_depth_<sha16>.png"}
        ONNX["DepthEngine.predict_depth()\n1. ONNX Runtime (model_fp16.onnx / model.onnx)\n2. Fallback PyTorch (Depth-Anything-V2-Small-hf)\n• Normalizacao Percentil [P2..P98]"]
        HALO["Face Shield 3D + Pos-Processamento Morfologico\n• FaceShieldDetector: YuNet ONNX (227 KB) -> Fallback Haar\n• Bilateral Depth-Affinity Gate + Escudo de Halo (0.65*amp)\n• Planarizacao Rosto-Rigido 94% + Plano Zero (depth - 0.45)"]
        WARP["renderizar_video_parallax_3d()\n• Curva S + Campo de Disparidade 3D float32\n• Camera ausente do mapa de profundidade\n• 1 cv2.remap sobre a imagem original\n• Pipe FFmpeg libx264 CRF 18 -> parallax-base atomico"]
        CAM["aplicar_movimento_camera_video()\n• Decodifica o parallax-base\n• Zoom/Pan isotropicos sem mapa de profundidade\n• 1 cv2.remap por quadro\n• Pipe FFmpeg libx264 CRF 18 -> video final atomico"]
        BATCH --> C_CAS
        C_CAS -->|"Sim"| CAM
        C_CAS -->|"Nao"| LAZY --> PREP --> C_DEP
        C_DEP -->|"Sim (0ms IA)"| HALO
        C_DEP -->|"Nao"| ONNX --> HALO
        HALO --> WARP --> CAM --> READY
    end

    CUR --> SPEC

    subgraph FF_GRAPH["4. Composicao Final do Bloco (BlockProcessor.cpp & FilterGraph.cpp)"]
        FG["FilterGraph::addVideoSource()\n• Nao reaplica zoompan\n• Aplica Blur Background (se contain 9:16), Vinheta, Sepia, Flash e Emojis"]
        READY --> FG
    end
```

---

## 3. Formulação Matemática do Parallax e da Câmera em Passagens Separadas

Seja $(W, H)$ a resolução de trabalho par da cena, $(c_x, c_y) = \left(\frac{W-1}{2}, \frac{H-1}{2}\right)$ o centro óptico e $D_c(x, y) \in [-0.45, +0.55]$ o mapa de disparidade suavizado com *Foreground Halo Dilation* ancorado no plano focal $0.45$. A síntese de profundidade gera primeiro um vídeo-base; os movimentos de câmera são calculados depois sobre cada quadro decodificado desse vídeo.

Para cada quadro $i \in \{0, \dots, F-1\}$, define-se o progresso normalizado $p = \frac{i}{F-1}$ e a curva de aceleração harmônica (*Cosine Ease-In-Out*):

$$u(p) = \frac{1 - \cos(\pi p)}{2} \in [0, 1], \qquad s(p) = 2u(p) - 1 \in [-1, +1]$$

### 3.1. Movimento de Câmera Pós-Parallax $(Z_{\text{eff}}(t), P_x(t))$
Dado o fator de zoom configurado pelo usuário $Z_u \ge 1.0$, o movimento é uma transformação uniforme do quadro do vídeo-base, sem termos dependentes de $D_c$:

- **Zoom In (`cam_move = 0`)**: $Z_{\text{eff}} = 1 + (Z_u - 1)u$
- **Zoom Out (`cam_move = 2`)**: $Z_{\text{eff}} = Z_u - (Z_u - 1)u$
- **Ping-Pong (`cam_move = 4`)**: $Z_{\text{eff}} = 1 + (Z_u - 1)u_{\triangle}$, onde $u_{\triangle}$ aplica suavização cosseno sobre $1 - |2p - 1|$
- **Pan Right / Left (`cam_move = 1, 3`)**: $Z_{\text{eff}} = Z_{\text{pan}} = \max(1.12, Z_u)$, com deslocamento lateral $P_x = \pm s \cdot \frac{W}{2}\left(1 - \frac{1}{Z_{\text{pan}}}\right) \cdot 0.92$
- **Sem movimento selecionado (`cam_move = -1`)**: mantém o leve respiro existente, $Z_{\text{eff}} = 1 + 0.03u$

### 3.2. Campo Vetorial de Disparidade 3D $(\Delta X_{3D}, \Delta Y_{3D})$
Escalonando a amplitude pela resolução ($A = \text{intensidade} \cdot 1.15 \cdot \frac{\min(W, H)}{1080}$), com intensidade limitada a **5–100** no fluxo do aplicativo. O novo teto mantém a escala linear: em 1080p, a amplitude de referência aumenta de aproximadamente 69 px em intensidade 60 para 115 px em intensidade 100; os deslocamentos reais continuam modulados por estilo e profundidade e podem gerar mais deformação em mapas de profundidade imprecisos.

1. **Órbita 2.5D (`style = 1`)**: $\Delta X_{3D} = -D_c \cdot A\cos(\pi u), \quad \Delta Y_{3D} = D_c \cdot 0.38A\sin(\pi u)$
2. **Pan + Tilt Diagonal 3D (`style = 2`)**: $\Delta X_{3D} = D_c \cdot sA, \quad \Delta Y_{3D} = D_c \cdot 0.45sA$
3. **Perspectiva Radial 3D (`style = 3`)**: $\Delta X_{3D} = 1.35sA \cdot \frac{x - c_x}{c_{\text{iso}}} D_c + 0.25A\sin(\pi u)D_c, \quad \Delta Y_{3D} = 1.35sA \cdot \frac{y - c_y}{c_{\text{iso}}} D_c$, com $c_{\text{iso}} = \max(c_x,c_y)$; o campo radial não depende do movimento de câmera selecionado.
4. **Horizontal Clássico 3D (`style = 4`)**: $\Delta X_{3D} = D_c \cdot 1.10sA, \quad \Delta Y_{3D} = 0$

### 3.3. Duas Amostragens Sub-Pixel Independentes
O primeiro `cv2.remap` combina somente o overscan anti-borda e o campo de profundidade, produzindo o vídeo-base:

$$map^{base}_x(x, y) = c_x + \frac{x-c_x}{Z_{\min}} - \Delta X_{3D}(x, y), \qquad map^{base}_y(x, y) = c_y + \frac{y-c_y}{Z_{\min}} - \Delta Y_{3D}(x, y)$$

Depois de codificado e decodificado, o vídeo-base recebe uma transformação uniforme de câmera, independente do mapa de profundidade:

$$map^{cam}_x(x, y) = c_x + \frac{(x-c_x)+P_x}{Z_{\text{eff}}}, \qquad map^{cam}_y(x, y) = c_y + \frac{y-c_y}{Z_{\text{eff}}}$$

Essa separação impede que a panorâmica altere os deslocamentos relativos calculados pela profundidade. Como a câmera é uma segunda passagem sobre vídeo codificado, há uma interpolação e uma codificação adicionais; portanto, reduz-se a interferência geométrica, mas não se promete ausência total de suavização ou de artefatos.

### 3.4. Proteção Facial Rosto-Rígido (*Face Shield 3D*)
Quando `Proteger Rostos 3D` (`face_protect = 1`, padrão ativo) está habilitado, `FaceShieldDetector` executa `cv2.FaceDetectorYN` (`face_detection_yunet_2023mar.onnx`, `227 KB`, `SHA-256` validado, com fallback 100% offline para *Haar Cascades* frontal + perfil) sobre uma cópia reduzida para `max_side = 640px` (`~4–8ms` em CPU). Para cada rosto $k$:
1. **Âncora $d_k^*$ nos 5 *Landmarks*:** mediana de $D$ sobre os dois olhos, ponta do nariz e cantos da boca.
2. ***Bilateral Depth-Affinity Gate*:** constrói a elipse craniana $E_k(x, y)$ rotacionada pelo ângulo inter-ocular $\theta$ com transição cosseno $C^1$ e a multiplica por $G_k(x, y) = \text{clip}\left(1 - \frac{\max(0,\; d_k^* - D(x, y) - 0.18)}{0.10},\; 0,\; 1\right)$, travando a máscara na silhueta exata do cabelo/orelha sem arrastar o fundo.
3. **Escudo de Silhueta + Planarização `94%`:** aplica dilatação de fundo proporcional à intensidade (`r_halo_face = round(0.65 * amp * res_scale)`) no anel externo ao rosto e nivela $D_{\text{final}} = (1 - 0.94 M) D_{\text{smooth}} + 0.94 M d_k^*$, reduzindo em **`94%`** o cisalhamento interno facial enquanto mantém `100%` da separação 3D cabeça vs. cenário e reutiliza em `0ms` os mapas `cache_depth_*.png` já gravados.

---

## 4. Contrato do Manifesto Batch e Validação

O arquivo temporário `parallax_batch_list.txt` utiliza 11 colunas delimitadas por `|` (mantendo compatibilidade retroativa com 4 a 10 colunas; `face_protect` assume `1` se omitido):

```text
input_path|output_path|duracao|amplitude|estilo_3d|cam_move|zoom_scale|target_w|target_h|fit_mode|face_protect
```

Para validar o motor offline a qualquer momento (testando `EXIF`, imagens sólidas sem `ZeroDivisionError`, parallax-base sem câmera, movimentos `Zoom Out` e `Zoom In` em segunda passagem, reuso do mesmo cache-base entre movimentos, *Cache Hit* de profundidade, proteção facial *Face Shield 3D* e escrita atômica H.264):

```powershell
python gerar_parallax.py --self-test
```

---

## 5. Curadoria de Parallax por Imagem na Timeline

Os botões **Ver Parallax** e **Refazer Parallax** ficam ao lado das ações da filmstrip e atuam somente sobre a imagem selecionada. A identificação combina o caminho absoluto normalizado da fonte com sua ocorrência na timeline, distinguindo imagens com o mesmo nome em pastas diferentes e entradas repetidas.

### 5.1. Ver Parallax

`Ver Parallax` resolve a especificação que será usada na próxima renderização: aplica o override salvo para aquela imagem, se existir; caso contrário, usa a configuração global do bloco. Se o parallax global estiver desligado e não houver override, não existe efeito associado para reproduzir. A operação reutiliza o arquivo de cache calculado pela mesma especificação; em um *cache miss*, envia um único job pelo manifesto batch existente, carrega o MP4 no player e inicia a reprodução.

A prévia usa a duração real da cena. `block_render_meta.txt` persiste essa duração em `tdur` e o caminho da fonte em `tsrc`, permitindo reconstruir a filmstrip sem depender do nome de arquivo ou da duração arredondada exibida no rótulo. Metadados antigos, sem esses campos, continuam usando o rótulo/duração padrão como fallback.

### 5.2. Refazer Parallax

`Refazer Parallax` abre controles locais de **amplitude** (`5..100`), **estilo 3D** (`1..4`) e **proteção facial**. Após gerar ou obter do cache a nova variante, grava os valores por meio de um arquivo temporário e substitui `temp_block_N/parallax_overrides.txt`, associados ao caminho normalizado e à ocorrência da imagem. Uma falha antes da geração válida não inicia a gravação do novo override.

Na próxima renderização, `TimelineBuilder::buildParallaxSpec()` carrega o override e substitui somente amplitude, estilo e proteção facial para aquele item. Movimento de câmera e escala de zoom continuam seguindo as configurações globais. A presença do override ativa o parallax para aquela imagem mesmo quando o controle global está desligado; as outras imagens continuam obedecendo às opções do bloco.

O conteúdo de `parallax_overrides.txt` participa da assinatura visual do bloco. Assim, alterar um override invalida o resultado final do bloco para renderização novamente, enquanto o cache determinístico das demais imagens permanece reutilizável. As opções locais também integram a chave do arquivo de parallax, separando variantes sem alterar a chave de profundidade compartilhada pela mesma imagem.

### 5.3. Contrato com o Núcleo Python

As duas ações reutilizam as 11 colunas de `parallax_batch_list.txt` descritas na seção 4. O núcleo `gerar_parallax_core.pyx` interpreta amplitude, estilo, movimento de câmera, escala de zoom, resolução, `fit_mode` e `face_protect`. A chave C++ versionada distingue os vídeos finais por câmera; o cache Python do vídeo-base ignora movimento e zoom, mas continua condicionado à geometria 3D, proteção facial e duração.
