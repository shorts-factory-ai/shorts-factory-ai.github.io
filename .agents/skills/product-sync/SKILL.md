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
