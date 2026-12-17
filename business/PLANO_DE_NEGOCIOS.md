# Plano de Negócios Enxuto — Shorts Factory AI (2026)

> **Documento interno estratégico (NÃO publicar em `public/` ou `docs/`).**
> **Base técnica (SSOT):** 22 módulos documentados em `product-docs/INDEX.md`.
> **Modelo de negócio:** Desktop Micro-SaaS (Windows 10/11) com assinatura recorrente mensal.

---

## 1. Resumo Executivo & Proposta de Valor
O **Shorts Factory AI** é uma fábrica desktop de vídeos 4K, Shorts, TikTok e Reels para Windows que automatiza toda a linha de produção — do roteiro pesquisado no Google até a renderização final em 4K (2160p) — combinando **IA local no PC do usuário** (Parallax 3D ONNX com Face Shield, isolamento de voz Demucs v4, remoção de fundo U²-Net) com **APIs BYOK** (*Bring Your Own Key*: Gemini, OpenAI, Pixabay, Epidemic Sound MCP e YouTube Data).

- **Promessa central:** *"Produza em minutos o que levaria horas de edição manual, com personagens consistentes, até 20 vozes e custo de nuvem sob controle do criador."*
- **Diferencial competitivo (Moat):**
  1. **Zero fila de render em nuvem / sem créditos abusivos:** o usuário usa o próprio hardware e suas chaves de API.
  2. **Consistência narrativa ponta a ponta:** Elenco Visual (`[P1]..[P20]`) sincronizado com Elenco Multi-Falante, Storyboard IA e Parallax 3D sem distorcer rostos.
  3. **Distribuição Dual-Build:** confiança nativa via **Microsoft Store (MSIX)** + versão direta **`.exe`** com auto-updater silencioso e autoposter em lote.

---

## 2. Público-Alvo (ICP — Ideal Customer Profile)

| Prioridade | Perfil (ICP) | Dor Principal | Por Que Compra o Shorts Factory AI |
| :--- | :--- | :--- | :--- |
| **Primário (Fase 1)** | **Criadores de Canais Dark / Faceless** (YouTube, TikTok, Reels — BR e Global) | Gastam 3–6h/vídeo editando cenas, legendas e vozes; ferramentas em nuvem cobram US$ 30–100/mês com limite rígido de créditos. | Produção em lote por blocos (1–30), Elenco Visual consistente, Parallax 3D cinematográfico e preço acessível. |
| **Secundário (Fase 2)** | **Social Media / Pequenas Agências de Conteúdo** | Precisam escalar volume de Reels/Shorts para 3–10 clientes sem contratar mais editores. | Templates reutilizáveis, marca d'água IA (U²-Net), legendas duplas e autoposter em lote (`.exe`). |
| **Oportunidade (Fase 2)** | **Educadores, Infoprodutores e Afiliados** | Querem presença diária em vídeo curto sem aparecer na câmera todo dia. | Roteiro com Google Search Grounding, TTS híbrido e exportação 9:16 + 16:9 em até 4K. |

---

## 3. Modelo de Receita, Precificação & Unit Economics

### 3.1 Estado Atual (Validado)
- **Plano Único Atual:** **R$ 19,90/mês** via checkout **Mercado Pago** (`public/checkout_integration.js` + Google Apps Script).
- **Entrada (PLG):** Download gratuito (Microsoft Store e `.exe`) para explorar a interface; ativação de licença mensal para produção ilimitada.

### 3.2 Evolução Recomendada de Precificação (PPP — Brasil vs. Global)
| Mercado | Preço Atual | Preço-Alvo (Validação) | Gateway Recomendado |
| :--- | :--- | :--- | :--- |
| **Brasil (PT-BR)** | R$ 19,90/mês | **R$ 19,90/mês** (entrada) → testar **R$ 29,90/mês** ou **Anual R$ 199/ano** após primeiros 50 pagantes | Mercado Pago (Pix + Cartão) |
| **Internacional (EN)** | R$ 19,90/mês (~US$ 3,50) | **US$ 9,90/mês** (intro) → **US$ 19/mês** ou **US$ 99/ano** | **Merchant of Record** (Lemon Squeezy ou Paddle) para cartão/PayPal global + impostos automáticos |

### 3.3 Unit Economics Estimado (Cenário BR — R$ 19,90/mês)
- **Custo variável de servidor/IA por assinante:** ~R$ 0,00 (processamento local + BYOK).
- **Taxa de pagamento estimada (~5%):** ~R$ 1,00/mês → **Margem Bruta: ~95% (~R$ 18,90/mês)**.
- **Retenção alvo inicial (Churn ≤ 15%/mês → vida média ~6,5 meses):**
  - **LTV estimado (BR):** `6,5 × R$ 18,90 ≈ R$ 122,85`.
  - **Teto saudável de CAC (`LTV / 3`):** até **R$ 40,00 por assinante pagante** em mídia paga (BR).
- **Alavanca Global (se US$ 14/mês com LTV de 6 meses ≈ US$ 78 / ~R$ 430):** o mesmo esforço de software gera **3,5× mais LTV** por cliente.

---

## 4. Canais de Aquisição & Funil de Conversão

### Motor 1 — Dogfooding Orgânico (Custo R$ 0, Prioridade Máxima)
- Usar o próprio **Shorts Factory AI** para produzir 3–5 vídeos curtos/semana (TikTok, Reels, YouTube Shorts) mostrando o "antes e depois" real (foto estática → Parallax 3D, elenco consistente, exportação 4K).
- Reaproveitar os roteiros bilíngues de `campaigns/` (PT-BR + EN).

### Motor 2 — Distribuição Orgânica na Microsoft Store + SEO
- Otimizar ficha da Microsoft Store (`9NDJMWTPL18V`) com palavras-chave de alta intenção (*AI video editor*, *YouTube Shorts maker*, *4K video automation*).
- Manter SEO técnico + Open Graph + `hreflang` em `shorts-factory-ai.github.io` (PT-BR + EN).

### Motor 3 — Conteúdo Técnico & Comunidades (Autoridade)
- Publicar bastidores de engenharia (Parallax 3D ONNX, Dual-Build MSIX, TTS Híbrido) no LinkedIn e blog técnico, além de demonstrações em comunidades de criadores de canais dark/YouTube.

### Motor 4 — Tráfego Pago (Somente Após Validar Conversão Orgânica)
- Escalar anúncios apenas quando a página converter consistentemente (meta: ≥ 2–3% de clique no checkout) e o CAC ficar abaixo de `LTV / 3`.

### Funil de Métricas
`Visualização (Vídeo/Busca)` → `Visita na Landing Page` → `Download Gratuito (Store/.exe)` → `Primeiro Projeto Criado` → `Assinatura Paga (R$ 19,90+)` → `Renovação Mensal`

---

## 5. Riscos Principais & Mitigações

| Risco | Impacto | Mitigação Prática |
| :--- | :--- | :--- |
| **Atrito de configuração BYOK** (usuário não sabe gerar chave Gemini/OpenAI) | Abandono antes do primeiro vídeo | Criar guia visual de 2 minutos ("Primeira Chave Gemini Grátis") em `suporte.html` e linkar dentro do app. |
| **Checkout único em BRL/Mercado Pago** | Perda de vendas no tráfego em inglês (`en/`) | Integrar Lemon Squeezy ou Paddle dedicado para a página `/en/` na Fase 2. |
| **Dependência de APIs de terceiros** (mudanças no Gemini/YouTube/yt-dlp) | Quebra temporária de fluxo | Arquitetura bimodal já existente (Editor Local, fallback de modelos, auto-updater silencioso no `.exe`). |
| **Compliance de marca** (TikTok/YouTube/Instagram) | Remoção de anúncio ou conta | Manter aviso legal de não afiliação em todo site, ficha da Store e legendas de campanha. |

---

## 6. Metas & Plano de Execução de 90 Dias

### Dias 1–30: Validação & Primeiras Vendas Consistentes
- [ ] Publicar 12+ vídeos curtos feitos por *dogfooding* (6 PT-BR + 6 EN) usando os hooks da campanha de lançamento.
- [ ] Adicionar guia rápido "Como pegar sua chave Gemini grátis em 2 minutos" na central de suporte.
- [ ] Instalar analytics leve sem comprometer privacidade (ex.: Cloudflare Web Analytics) para medir visitas e cliques nos botões de download e checkout.
- **Meta Mês 1:** 100+ instalações gratuitas e **10–20 assinantes ativos** (MRR ~R$ 200–400).

### Dias 31–60: Otimização de Conversão & Checkout Global
- [ ] Coletar feedback dos primeiros 10 assinantes (qual recurso mais usam e onde travam).
- [ ] Implementar plano anual (ex.: R$ 199/ano BR) para melhorar fluxo de caixa e reduzir churn.
- [ ] Estruturar checkout internacional em USD (Lemon Squeezy / Paddle) para `public/en/index.html`.
- **Meta Mês 2:** **40–60 assinantes ativos** (MRR ~R$ 800–1.500).

### Dias 61–90: Escala Controlada
- [ ] Rodar testes A/B pagos com os 2 hooks orgânicos de maior retenção (orçamento controlado respeitando `CAC < LTV / 3`).
- [ ] Avaliar programa de afiliados/indicação para criadores de canais dark (ex.: 30% recorrente).
- **Meta Mês 3:** **100+ assinantes ativos** (MRR ≥ R$ 2.500–4.000 somando BR + USD).
