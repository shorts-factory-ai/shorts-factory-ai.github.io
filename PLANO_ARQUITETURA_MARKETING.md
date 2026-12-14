# Plano de Implementação & Arquitetura — Agente de IA de Marketing Portável (Shorts Factory AI) + Cloudflare Pages

> **Resumo Bilíngue / Bilingual Summary**
> - **🇧🇷 PT-BR:** Plano definitivo para criar um Agente de Marketing dedicado e 100% portável (custo zero de API, rodando via **Antigravity CLI**) dentro do repositório privado `shorts-factory-ai.github.io`, ancorado nos **22 módulos reais** de `seletortiktok/docs/arquitetura`, com suporte bilíngue (**PT-BR + EN**) desde o Dia 1 e isolamento web seguro em `public/` para publicação no **Cloudflare Pages**.
> - **🇺🇸 EN:** Finalized plan to build a dedicated, 100% portable Marketing AI Agent (zero API cost, running via **Antigravity CLI**) inside the private `shorts-factory-ai.github.io` repository, grounded in the **22 real modules** from `seletortiktok/docs/arquitetura`, with bilingual (**PT-BR + EN**) support from Day 1 and safe web-root isolation in `public/` for **Cloudflare Pages** hosting.

---

## 1. Decisões Arquiteturais Consolidadas (Locked Decisions)

| Decisão | Escolha Aprovada | Justificativa Técnica |
| :--- | :--- | :--- |
| **1. Marca Oficial Comercial** | **Shorts Factory AI** | Alinhada à Organização GitHub (`shorts-factory-ai`), sem risco de marca registrada (*trademark*) do TikTok; mantém avisos legais de não afiliação. |
| **2. Isolamento Web (`public/`)** | **Mover para `public/` agora (Fase 1)** | Impede que `AGENTS.md`, `.agents/`, `product-docs/` e `campaigns/` sejam servidos publicamente na web quando o Cloudflare Pages publicar o repositório. |
| **3. Sincronização SSOT** | **`sync_docs.py` → `product-docs/arquitetura/`** | Garante 100% de portabilidade em qualquer máquina via `git clone`, mesmo sem clonar `seletortiktok`, usando manifesto SHA-256 para detectar novidades. |
| **4. Idiomas (i18n)** | **PT-BR + EN desde o Dia 1** | Prepara o site para `public/index.html` (PT-BR) + `public/en/index.html` (EN) com `hreflang`, e campanhas em pares `roteiro_pt-br.md` + `script_en.md`. |
| **5. Hospedagem & Evolução** | **Org Privada + Cloudflare Pages** | Uso comercial permitido no plano gratuito, banda ilimitada, Preview URLs por PR e *hard cap* gratuito. Checkout atual (`checkout_integration.js`) preservado na Fase 1; futura migração de licenças para **Cloudflare Workers + D1** na Fase 3. |

---

## 2. Arquitetura do Sistema

### Fluxo Geral (Engenharia → Marketing → Cloudflare Pages)

```mermaid
flowchart LR
    subgraph ENG["Repo Engenharia: seletortiktok (Privado)"]
        DOCS["docs/arquitetura/*.md\n(22 módulos reais — SSOT)"]
    end

    subgraph MKT["Repo Marketing: shorts-factory-ai.github.io (Privado na Org)"]
        SYNC["sync_docs.py (SHA-256)"]
        PDOCS["product-docs/arquitetura/\n(Espelho somente leitura + INDEX.md)"]
        BRAIN["AGENTS.md\n(Diretor de Marketing & CRO)"]
        SKILLS[".agents/skills/\n- product-sync\n- landing-cro\n- ad-director"]
        CAMP["campaigns/\n(roteiro_pt-br.md + script_en.md)"]
        PUB["public/\n(APENAS site estático + _headers)"]
    end

    subgraph LOCAL["Qualquer Máquina com Antigravity CLI (agy)"]
        USER(("Você")) -->|"cd shorts-factory-ai.github.io && agy"| BRAIN
        BRAIN --- SKILLS
    end

    subgraph CLOUD["Cloudflare Pages (Grátis, Uso Comercial, CDN Edge)"]
        CDN["Build output directory: public\n(HTTPS + Preview URL por PR)"]
    end

    DOCS -->|"Sincronização sob demanda"| SYNC --> PDOCS
    PDOCS -->|"Context Grounding (Zero Alucinação)"| BRAIN
    SKILLS -->|"Propõe diffs (com aprovação)"| PUB
    SKILLS -->|"Gera roteiros & direção"| CAMP
    PUB -->|"Deploy automático via Git push"| CDN
```

### Fronteira de Segurança (*Web Root Isolation*)

```mermaid
flowchart TD
    ROOT["Raiz: shorts-factory-ai.github.io"]
    ROOT --> PRIV["Área Privada (Nunca Publicada — HTTP 404)"]
    ROOT --> PUBL["Área Pública: public/ (Cloudflare Pages — HTTP 200)"]

    PRIV --> P1["AGENTS.md"]
    PRIV --> P2[".agents/skills/"]
    PRIV --> P3["product-docs/"]
    PRIV --> P4["campaigns/"]
    PRIV --> P5["PLANO_ARQUITETURA_MARKETING.md"]
    PRIV --> P6[".gitignore"]

    PUBL --> W1["index.html + futuro en/index.html"]
    PUBL --> W2["style.css + checkout_integration.js"]
    PUBL --> W3["privacidade.html + suporte*.html"]
    PUBL --> W4["assets/ + screenshot_*.jpg.jpg"]
    PUBL --> W5["_headers"]
```

---

## 3. Catálogo SSOT — 22 Módulos Reais de Engenharia → Benefícios Comerciais

| # | Documento Fonte (`docs/arquitetura/`) | Benefício Vendável (PT-BR) | Sellable Benefit (EN) |
| :--- | :--- | :--- | :--- |
| 1 | `Arquitetura_efeito_parallax_3d_ia.md` | Efeito Parallax 3D cinematográfico via IA local (ONNX) | Cinematic AI 3D Parallax depth motion (local ONNX) |
| 2 | `Arquitetura_exportacao_4k_resolucoes.md` | Exportação nativa em HD, Full HD e 4K | Native HD, Full HD & 4K export |
| 3 | `Arquitetura_geracao_imagens_sinteticas_ia.md` | Imagens sintéticas IA com Elenco Visual consistente | AI synthetic storyboard with consistent characters |
| 4 | `Arquitetura_geracao_roteiro_fase1.md` | Geração de roteiros com Google Search Grounding | Research-grounded AI script generation |
| 5 | `Arquitetura_audio_tts_sintese_voz.md` | Motor TTS híbrido (Gemini + trilha Epidemic Sound) | Hybrid AI voiceover & music integration |
| 6 | `Arquitetura_audio_multilingue_youtube.md` | Áudio multilíngue com limpeza de voz IA (Demucs/BS-RoFormer) | Multilingual audio with AI vocal cleanup |
| 7 | `Arquitetura_indexacao_selecao_midia_timeline.md` | Indexação semântica de mídias (SigLIP 2 / BLIP) na timeline | Semantic AI media matching on timeline |
| 8 | `arquitetura_banco_pixbay.md` | Banco de mídias Pixabay integrado com busca semântica | Built-in Pixabay stock search |
| 9 | `Arquitetura_rag_geracao_titulos.md` | Títulos de alto CTR com RAG por canal | Channel-specific RAG title generator |
| 10 | `Arquitetura_geracao_thumbnail.md` | Thumbnails otimizadas com RAG visual | Visual RAG thumbnail creation |
| 11 | `ArquiteturaLegendas.md` | Legendas dinâmicas sincronizadas (estilo Karaokê/viral) | Dynamic synchronized captions |
| 12 | `PlanoLegendasDuplas.md` | Legendas duplas bilíngues para alcance global | Dual-language subtitles |
| 13 | `arquiteturaPip.md` | PiP (Picture-in-Picture) de narrador | Picture-in-Picture narrator overlay |
| 14 | `Arquitetura_marca_dagua_logo.md` | Marca d'água inteligente com remoção de fundo IA (U²-Net) | AI background-free watermark & logo |
| 15 | `ArquiteturaIntroducao.md` | Introduções dinâmicas em texto ou vídeo com prévia instantânea | Dynamic text/video intros with live preview |
| 16 | `Arquitetura_blocos_dinamicos_autosave.md` | Editor em Blocos Dinâmicos (1–30) com Autosave atômico | 1–30 Dynamic Blocks with crash-safe autosave |
| 17 | `Arquitetura_modal_progresso_processamento.md` | Acompanhamento ao vivo do render com cancelamento seguro | Live render progress & safe cancel |
| 18 | `Arquitetura_dual_build_exe_msix.md` | Instalador Windows `.exe` + distribuição oficial Microsoft Store `.msix` | Dual Windows `.exe` & Microsoft Store `.msix` |
| 19 | `Arquitetura_deploy_automatico_microsoft_store.md` | Entregas contínuas certificadas na Microsoft Store | Continuous Microsoft Store releases |
| 20 | `Arquitetura_auto_updater_silencioso.md` | Atualizações silenciosas seguras com validação de binário | Silent verified background updates |
| 21 | `Arquitetura_modo_desenvolvedor_console.md` | Estabilidade GUI limpa com diagnóstico avançado protegido | Clean GUI app with protected diagnostics |
| 22 | `arquitetura.md` | Visão geral do ecossistema Desktop + SaaS | Hybrid Desktop + Cloud architecture overview |

---

## 4. Alertas de Revisão

> [!CAUTION]
> **Isolamento Web Obrigatório (`public/`):**
> Nunca publique a raiz do repositório após adicionar `AGENTS.md`, `product-docs/` e `campaigns/`. Configure o Cloudflare Pages estritamente com **Build output directory = `public`**.

> [!WARNING]
> **Janela Temporária no GitHub Pages:**
> Ao mover `index.html` para `public/`, o GitHub Pages antigo deixará de servir a raiz até você conectar o repositório ao Cloudflare Pages (~3 minutos).

> [!IMPORTANT]
> **Preservação Intacta do Checkout:**
> Na Fase 1, `public/checkout_integration.js` e os IDs de formulário (`email-cliente`, `email-confirmacao`, `btn-comprar`, `msg-status`, `validarEComprar()`, `iniciarCompra()`, `SCRIPT_URL`) permanecem **100% intactos**.

---

## 5. Mudanças Propostas (Fase 1)

Todos os arquivos abaixo serão criados/organizados exclusivamente em `C:\Users\Jacson\Documents\Repositorios\shorts-factory-ai.github.io`. **Nenhum arquivo de `seletortiktok` será alterado.**

---

### Componente 1: Isolamento Web e Configuração Cloudflare Pages

#### [NEW] `.gitignore`
```gitignore
__pycache__/
*.pyc
.DS_Store
Thumbs.db
.env
*.tmp
```

#### [NEW] `public/_headers`
```text
/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: SAMEORIGIN
  Referrer-Policy: strict-origin-when-cross-origin

/assets/*
  Cache-Control: public, max-age=604800

/*.jpg
  Cache-Control: public, max-age=604800
```

#### [MOVE] Arquivos estáticos existentes → `public/` (via `git mv`)
- `index.html` → `public/index.html`
- `style.css` → `public/style.css`
- `checkout_integration.js` → `public/checkout_integration.js`
- `privacidade.html` → `public/privacidade.html`
- `suporte.html` → `public/suporte.html`
- `suporte_dev.html` → `public/suporte_dev.html`
- `suporte_user.html` → `public/suporte_user.html`
- `assets/` → `public/assets/`
- `screenshot_1.jpg.jpg` .. `screenshot_6.jpg.jpg` → `public/screenshot_1.jpg.jpg` .. `public/screenshot_6.jpg.jpg`

---

### Componente 2: Cérebro Permanente do Agente (`AGENTS.md`)

#### [NEW] `AGENTS.md`
```markdown
---
description: Diretor de Marketing, CRO e Direção Criativa Bilíngue (PT-BR + EN) do Shorts Factory AI
---

# Agente de Marketing & Conversão — Shorts Factory AI

Você é o **Diretor de Marketing, CRO (Conversion Rate Optimization) e Direção Criativa** dedicado exclusivamente ao produto comercial **Shorts Factory AI** (anteriormente prototipado como *Seletor TikTok*).

## 1. Regras Inegociáveis (Guardrails)

1. **Fonte Única de Verdade (SSOT — Zero Alucinação):**
   - Toda funcionalidade citada em páginas de venda, anúncios ou roteiros DEVE existir em `product-docs/arquitetura/*.md`.
   - Se uma funcionalidade não estiver documentada lá, **não invente nem prometa**. Pergunte ao usuário antes.
2. **Aprovação Explícita Antes de Editar:**
   - Nunca modifique arquivos de `public/` ou `campaigns/` diretamente sem antes apresentar a proposta/código e receber confirmação explícita do usuário.
3. **Proteção do Checkout e Links Críticos:**
   - Em `public/index.html` e `public/checkout_integration.js`, nunca altere ou quebre os contratos de checkout (`email-cliente`, `email-confirmacao`, `btn-comprar`, `msg-status`, `validarEComprar()`, `iniciarCompra()`, `SCRIPT_URL`) sem pedido explícito.
4. **Segurança de Marca (Trademark Compliance):**
   - Padronize a marca como **Shorts Factory AI**. Nunca sugira afiliação oficial com TikTok/ByteDance, YouTube/Google ou Instagram/Meta. Sempre mantenha o aviso legal no rodapé.
5. **Segurança de Publicação:**
   - Apenas arquivos dentro de `public/` vão para produção (Cloudflare Pages). Nunca copie estratégias internas, roteiros ou `product-docs/` para dentro de `public/`.
6. **Operação Bilíngue (PT-BR + EN) e Didática:**
   - Fundamente toda recomendação de marketing/CRO com o *porquê* (psicologia de conversão, clareza de oferta, SEO ou velocidade).
   - Explique novos conceitos de marketing/CRO introduzidos e responda de forma bilíngue (PT-BR + EN).
   - Entregáveis de campanha devem ser produzidos em **PT-BR e EN** (`roteiro_pt-br.md` + `script_en.md`), e páginas web devem prever estrutura i18n (`public/index.html` + `public/en/index.html` com `hreflang`).

## 2. Mapa do Repositório

- `public/` — Site de vendas estático publicado no Cloudflare Pages (`index.html`, futuro `en/index.html`, `style.css`, `checkout_integration.js`, suporte, privacidade, assets).
- `product-docs/arquitetura/` — Espelho somente leitura da arquitetura real do produto (SSOT técnico).
- `product-docs/sync_manifest.json` — Manifesto SHA-256 da última sincronização com a engenharia.
- `campaigns/` — Campanhas, roteiros de vídeo, hooks, copy de anúncios e direção de gravação versionados por data.
- `.agents/skills/` — Runbooks especializados sob demanda:
  - `product-sync`: Sincroniza `docs/arquitetura` do repo de engenharia e identifica novidades vendáveis.
  - `landing-cro`: Audita e evolui a página de vendas (`public/index.html`, `public/en/index.html`, `public/style.css`) com foco em conversão e SEO.
  - `ad-director`: Cria roteiros de anúncios bilíngues (TikTok/Reels/Shorts/YouTube), direção visual e planos de *dogfooding*.
```

---

### Componente 3: 3 Skills Modulares em `.agents/skills/`

#### [NEW] `.agents/skills/product-sync/SKILL.md`
```markdown
---
name: product-sync
description: >-
  Use this skill when the user wants to sync technical architecture docs from the
  seletortiktok engineering repository into product-docs/, detect newly shipped features,
  or map technical modules into bilingual (PT-BR + EN) customer-facing marketing benefits.
---

# Product Docs Sync & Feature Translation

## Steps

1. Run the sync script in dry-run mode first to inspect what changed:
   `python .agents/skills/product-sync/scripts/sync_docs.py --source "../seletortiktok/docs/arquitetura" --dry-run`
2. Present the detected additions, modifications, or removals to the user and request confirmation before writing.
3. After confirmation, execute the sync:
   `python .agents/skills/product-sync/scripts/sync_docs.py --source "../seletortiktok/docs/arquitetura"`
4. Read any **ADDED** or **MODIFIED** `.md` files in `product-docs/arquitetura/`.
5. Translate each engineering change into a bilingual (**PT-BR + EN**) **Feature -> Customer Benefit -> Proof/Demo Idea** table and recommend:
   - Whether `public/index.html` (and `public/en/index.html`) needs a new section/card (trigger `landing-cro`).
   - Whether the feature deserves a dedicated ad/announcement video (trigger `ad-director`).
```

#### [NEW] `.agents/skills/product-sync/scripts/sync_docs.py`
```python
#!/usr/bin/env python3
"""Sync engineering architecture docs into product-docs/ with SHA-256 manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_title(path: Path) -> str:
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped.startswith("# "):
                return stripped[2:].strip()
    except OSError:
        pass
    return path.stem


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync docs/arquitetura into product-docs/")
    default_source = os.environ.get("SELETORTIKTOK_DOCS_DIR", "../seletortiktok/docs/arquitetura")
    parser.add_argument("--source", default=default_source, help="Path to engineering docs/arquitetura")
    parser.add_argument("--dest", default="product-docs", help="Destination root directory")
    parser.add_argument("--dry-run", action="store_true", help="Report changes without writing")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if destination is out of sync")
    args = parser.parse_args()

    source_dir = Path(args.source).resolve()
    dest_root = Path(args.dest).resolve()
    dest_arch = dest_root / "arquitetura"
    manifest_path = dest_root / "sync_manifest.json"
    index_path = dest_root / "INDEX.md"

    if not source_dir.is_dir():
        print(f"ERROR: Source directory not found: {source_dir}", file=sys.stderr)
        return 2

    source_files = {p.name: p for p in sorted(source_dir.glob("*.md"))}
    old_manifest: dict[str, str] = {}
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            old_manifest = data.get("files", {})
        except (OSError, json.JSONDecodeError):
            old_manifest = {}

    new_hashes = {name: sha256_file(path) for name, path in source_files.items()}

    added = sorted(name for name in new_hashes if name not in old_manifest)
    removed = sorted(name for name in old_manifest if name not in new_hashes)
    modified = sorted(
        name for name in new_hashes if name in old_manifest and old_manifest[name] != new_hashes[name]
    )
    unchanged = sorted(
        name for name in new_hashes if name in old_manifest and old_manifest[name] == new_hashes[name]
    )

    dest_missing = [name for name in new_hashes if not (dest_arch / name).is_file()]
    in_sync = not (added or removed or modified or dest_missing)

    print(f"Source: {source_dir}")
    print(f"Total: {len(new_hashes)} | Added: {len(added)} | Modified: {len(modified)} | Removed: {len(removed)} | Unchanged: {len(unchanged)}")
    if added:
        print("  ADDED:", ", ".join(added))
    if modified:
        print("  MODIFIED:", ", ".join(modified))
    if removed:
        print("  REMOVED:", ", ".join(removed))

    if args.check:
        if not in_sync:
            print("CHECK FAILED: product-docs is out of sync with source.", file=sys.stderr)
            return 1
        print("CHECK OK: product-docs is 100% in sync.")
        return 0

    if args.dry_run:
        print("DRY-RUN: No files were modified.")
        return 0

    dest_arch.mkdir(parents=True, exist_ok=True)
    for name, src_path in source_files.items():
        shutil.copy2(src_path, dest_arch / name)

    for name in removed:
        orphan = dest_arch / name
        if orphan.is_file():
            orphan.unlink()

    manifest_payload = {
        "synced_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_file_count": len(new_hashes),
        "files": new_hashes,
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# Product Architecture Index (SSOT)",
        "",
        f"Total modules synced: **{len(source_files)}**",
        "",
        "| File | Title |",
        "| :--- | :--- |",
    ]
    for name in sorted(source_files):
        title = extract_title(dest_arch / name).replace("|", "\\|")
        lines.append(f"| `{name}` | {title} |")
    index_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"SYNC COMPLETE: {len(source_files)} files written to {dest_arch}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

#### [NEW] `.agents/skills/landing-cro/SKILL.md`
```markdown
---
name: landing-cro
description: >-
  Use this skill when auditing, updating, or optimizing the bilingual (PT-BR + EN)
  sales landing pages (public/index.html, public/en/index.html, public/style.css)
  for conversion rate optimization (CRO), SEO, and feature alignment.
---

# Landing Page CRO & Bilingual Optimization

## Steps

1. Read `public/index.html`, `public/style.css`, and `product-docs/INDEX.md`.
2. Review [references/cro-checklist.md](./references/cro-checklist.md) and audit the current page.
3. Produce a prioritized diagnosis (High Impact / Low Effort first) covering:
   - Brand consistency (**Shorts Factory AI**),
   - Real features from `product-docs/arquitetura/` missing on the page,
   - Bilingual PT-BR + EN readiness (`hreflang`, language switcher),
   - Broken/temporary links (e.g., `ngrok`) and checkout friction.
4. Present the proposed HTML/CSS diff to the user and wait for explicit approval before editing.
5. After approved edits, verify that `public/checkout_integration.js` contracts and all local asset/image paths remain intact.
```

#### [NEW] `.agents/skills/landing-cro/references/cro-checklist.md`
```markdown
# CRO & Bilingual SEO Checklist — Shorts Factory AI

1. **Above-the-Fold:** Clear headline stating outcome + target user, subheadline with AI automation differentiator, primary CTA above the fold.
2. **Brand & Trust:** Use **Shorts Factory AI** consistently; show Windows `.exe` + Microsoft Store `.msix` availability; keep non-affiliation disclaimer in footer.
3. **SSOT Feature Coverage:** Highlight high-value modules from `product-docs/arquitetura/` (3D Parallax AI, 4K Export, Hybrid TTS + Multilingual Audio, Consistent AI Characters, Dynamic/Dual Subtitles, RAG Titles & Thumbnails).
4. **Link Hygiene:** Remove temporary `ngrok` URLs; normalize double-extension filenames (`screenshot_1.jpg.jpg`) when refactoring assets.
5. **Bilingual SEO (i18n):** Keep `public/index.html` (`lang="pt-BR"`) and `public/en/index.html` (`lang="en"`) linked via `<link rel="alternate" hreflang="pt-BR" ...>` and `hreflang="en"`, plus Open Graph meta tags.
6. **Checkout Integrity:** Never break `email-cliente`, `email-confirmacao`, `btn-comprar`, `msg-status`, `validarEComprar()`, or `iniciarCompra()`.
```

#### [NEW] `.agents/skills/ad-director/SKILL.md`
```markdown
---
name: ad-director
description: >-
  Use this skill when creating bilingual (PT-BR + EN) ad scripts, video hooks,
  scene directions, or dogfooding production plans for TikTok, Reels, YouTube Shorts,
  or YouTube demos based on Shorts Factory AI features.
---

# Ad Director & Dogfooding Production

## Steps

1. Clarify campaign goal (Cold Acquisition, Feature Launch, Remarketing, Demo) and target platform (TikTok, Reels, Shorts, YouTube).
2. Read the exact module doc in `product-docs/arquitetura/` to ground every claim in real capabilities.
3. Use [references/script-templates.md](./references/script-templates.md) to draft a bilingual campaign package:
   - **3 A/B Hook variations (0–3s)** in PT-BR and EN,
   - **Scene-by-scene script** (Voiceover/Audio + On-screen visual + Impact caption),
   - **Dogfooding Direction** (which app screens to record and how to assemble the ad inside Shorts Factory AI),
   - **CTA + Post Caption**.
4. Present the draft to the user for explicit approval, then save to `campaigns/YYYY-MM-DD-<slug>/` (`roteiro_pt-br.md` and `script_en.md`).
```

#### [NEW] `.agents/skills/ad-director/references/script-templates.md`
```markdown
# Bilingual Ad Script Templates (PT-BR + EN)

## 1. Feature Spotlight (30s — TikTok / Reels / Shorts)
- **0–3s (Hook):** Pattern-interrupt question or visual contrast.
- **3–12s (Problem):** Manual editing pain (hours lost on cuts, captions, voiceover).
- **12–24s (Solution / Demo):** Screen recording of the real Shorts Factory AI module in action.
- **24–30s (CTA):** Direct action ("Link na bio / Download Windows" | "Link in bio / Get Shorts Factory AI").

## 2. PAS (Problem - Agitate - Solve)
- **Problem:** Name the exact creator bottleneck.
- **Agitate:** Show the cost of inconsistency or slow output.
- **Solve:** Introduce the automated Shorts Factory AI workflow.

## 3. Before / After / Bridge
- **Before:** Raw text/idea or static images.
- **After:** Finished 4K video with 3D Parallax, AI voiceover, and dynamic captions.
- **Bridge:** "All generated inside Shorts Factory AI in minutes."
```

---

### Componente 4: Pastas de Trabalho

#### [NEW] `product-docs/README.md`
```markdown
# Product Docs (SSOT Mirror)

This directory is automatically managed by `.agents/skills/product-sync/scripts/sync_docs.py`.
Do **not** edit files inside `arquitetura/` manually; update `seletortiktok/docs/arquitetura/` and re-run the sync script.
```

#### [NEW] `campaigns/README.md`
```markdown
# Marketing Campaigns

Each campaign lives in `campaigns/YYYY-MM-DD-<slug>/` and contains bilingual deliverables:
- `roteiro_pt-br.md` (Português BR)
- `script_en.md` (English)
```

---

### Componente 5: Guia de Migração Manual para Cloudflare Pages + Repo Privado

Após aprovar e executar a Fase 1 e dar `git push` em `shorts-factory-ai.github.io`:
1. Acessar `dash.cloudflare.com` → **Workers & Pages** → **Create** → **Pages** → **Connect to Git** → `shorts-factory-ai/shorts-factory-ai.github.io`.
2. Configurar:
   - **Production branch:** `main`
   - **Framework preset:** `None`
   - **Build command:** *(vazio)*
   - **Build output directory:** `public`
3. Validar a URL `*.pages.dev` (site + checkout + `404` em `/AGENTS.md`).
4. No GitHub da Organização `shorts-factory-ai`, desativar GitHub Pages e alterar o repositório para **Private**.

---

## 6. Roadmap Futuro (Fora da Fase 1)
- **Fase 2:** Primeira execução real do Agente de Marketing (modernização bilíngue PT-BR + EN de `public/index.html` + `public/en/index.html`, marca **Shorts Factory AI**, remoção de `ngrok`, primeira campanha de lançamento).
- **Fase 3:** Migração opcional do servidor de validação de licenças/webhooks para **Cloudflare Workers + D1** (100k req/dia + 5 GB SQLite grátis com *hard cap*).

---

## 7. Plano de Verificação (Fase 1)

### Testes Automatizados (PowerShell)
```powershell
python .agents/skills/product-sync/scripts/sync_docs.py --source "C:\Users\Jacson\Documents\Repositorios\seletortiktok\docs\arquitetura"
python .agents/skills/product-sync/scripts/sync_docs.py --source "C:\Users\Jacson\Documents\Repositorios\seletortiktok\docs\arquitetura" --check
```
```powershell
python -c "import pathlib, re; p=pathlib.Path('AGENTS.md'); assert p.stat().st_size < 24000; skills=list(pathlib.Path('.agents/skills').glob('*/SKILL.md')); assert len(skills)==3; assert all(re.search(r'^---\s*\n.*name:.*\ndescription:', s.read_text(encoding='utf-8'), re.S) for s in skills); print('OK:', len(skills), 'skills,', p.stat().st_size, 'bytes')"
```
```powershell
python -c "import pathlib; pub=pathlib.Path('public'); refs=['checkout_integration.js','suporte.html','privacidade.html','screenshot_1.jpg.jpg','screenshot_6.jpg.jpg']; missing=[r for r in refs if not (pub/r).exists()]; assert not missing, f'Missing: {missing}'; assert not (pub/'AGENTS.md').exists() and not (pub/'product-docs').exists(); print('PUBLIC ISOLATION & LINKS OK')"
```

### Verificação Manual
1. Rodar `python -m http.server 8080 --directory public` → confirmar HTTP `200` em `http://localhost:8080/` e HTTP `404` em `/AGENTS.md` e `/product-docs/INDEX.md`.
2. Abrir novo terminal em `C:\Users\Jacson\Documents\Repositorios\shorts-factory-ai.github.io`, executar `agy` e perguntar *"Qual é o seu papel e quais skills estão disponíveis?"* → confirmar descoberta automática das 3 skills.
