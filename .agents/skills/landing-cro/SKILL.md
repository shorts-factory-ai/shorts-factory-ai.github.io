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
