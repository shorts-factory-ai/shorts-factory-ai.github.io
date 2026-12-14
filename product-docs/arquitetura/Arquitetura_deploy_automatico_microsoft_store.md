# 🚀 Arquitetura: Deploy Automático e CI/CD Dual-Build para a Microsoft Store

Este documento detalha o pipeline de entrega contínua ([release.yml](../../.github/workflows/release.yml)) e o publicador Python ([publish_store.py](../../packaging/msix/publish_store.py)) responsáveis por gerar, validar e submeter pacotes **MSIX** (`ShortsFactoryAI_vX.Y.Z.msix`) na **Microsoft Store Submission REST API v1.0** e **Azure Blob Storage**, preservando independência total da publicação do instalador `.exe` (Inno Setup).

---

## 1. Visão Geral e Isolamento de Falhas (Fault Isolation)

O workflow é dividido em dois jobs distintos no GitHub Actions:

1. **`build` (`windows-latest`):**
   - Resolve a versão unificada da release (`steps.resolve_build.outputs.app_version`), prepara cache de `ffmpeg.exe` / `ffprobe.exe` e baixa sempre a versão mais recente de `yt-dlp.exe` e `deno.exe`.
   - Compila o aplicativo `.exe` via [build_release.bat](../../build_release.bat), gera o instalador Inno Setup (`Instalador_Seletor_Setup.exe`), compila o pacote isolado Store via [build_msix.ps1](../../packaging/msix/build_msix.ps1) (`ShortsFactoryAI_vX.Y.Z.msix`), publica o artefato `msix-store-package` (`ShortsFactoryAI_v*.msix`, `release_notes.txt` e `store_release_notes.txt`) **antes** das etapas de release no GitHub, e realiza o upload dos ativos para os repositórios GitHub privado (incluindo `.msix`) e público (apenas `.exe`).
2. **`deploy_microsoft_store` (`ubuntu-latest`):**
   - Depende de `needs.build.outputs.msix_ready == 'success'` com `always()`.
   - Consome o artefato `msix-store-package` e executa [publish_store.py](../../packaging/msix/publish_store.py). Falhas na submissão ou credenciais ausentes não invalidam o instalador `.exe` já publicado.

---

## 2. Gatilhos, Versão Unificada, Caches e Notas de Versão

### 2.1 Gatilhos (`push` vs `workflow_dispatch`)

- **`push` em tags `v*`:** executa build completo (`.exe` + `.msix`), sync do mirror `models-v1`, releases no GitHub e dispara `deploy_microsoft_store` usando `MSSTORE_PUBLISH_MODE` (padrão `draft`).
- **`workflow_dispatch`:** aceita três inputs:
  - `build_mode` (`'1'` = Full, `'2'` = Fast Python): se `store_deploy != 'skip'` e `build_mode != '1'`, o CI **força `build_mode = "1"`** automaticamente para garantir que `dist/` e todas as DLLs do MSYS2 existam em um runner limpo antes do `build_msix.ps1`.
  - `store_deploy` (`'skip'`, `'draft'`, `'commit'`): controla a construção/publicação MSIX fora de tags.
  - `msix_version`: sobrescreve a versão quando disparado em branch (`main`). Se `store_deploy != 'skip'`, o pipeline bloqueia versões inválidas como `"dev"` ou `"main"`.

### 2.2 Separação de Caches Externos e Mirror SHA-256

- **FFmpeg fixo (`FFMPEG_VERSION`) vs `yt-dlp.exe` / `deno.exe`:** o cache `actions/cache@v4` guarda exclusivamente `ffmpeg.exe` e `ffprobe.exe` (chave `external-ffmpeg-${{ env.FFMPEG_VERSION }}-v2`). `yt-dlp.exe` e `deno.exe` são baixados sempre atualizados fora desse cache, garantindo compatibilidade atual do YouTube sem depender de auto-update `yt-dlp -U` dentro da Store.
- **Etapa 6.5 (Mirror `models-v1`):** executada tanto em `push` de tags `v*` quanto em `workflow_dispatch` quando `store_deploy != 'skip'`, atualizando `dist/models_mirror.json` antes do empacotamento MSIX.

### 2.3 Notas de Versão Duplas (`release_notes.txt` vs `store_release_notes.txt`)

- **`release_notes.txt`:** contém instruções de download do instalador `.exe` para GitHub Releases.
- **`store_release_notes.txt`:** texto limpo (máximo 1400 caracteres, sem links/instruções de `.exe`), usado preferencialmente pelo job `deploy_microsoft_store` ao atualizar `releaseNotes` na Store.

---

## 3. Autenticação e GitHub Secrets

### 3.1 Secrets de Identidade do Pacote MSIX (`build` — Etapa 7.5)
Exigidos sem fallback silencioso para GUID dummy sempre que `refs/tags/` ou `store_deploy != 'skip'`:
- `MSIX_IDENTITY_NAME`: nome reservado da identidade no Partner Center.
- `MSIX_PUBLISHER`: `CN=...` oficial atribuído à conta de desenvolvedor.
- `MSIX_PUBLISHER_DISPLAY`: nome de exibição do editor.

### 3.2 Secret Opcional de Segurança de Build
- `DEV_MODE_PASSWORD_HASH`: repassado opcionalmente para `build_release.bat` e `build_msix.ps1` (via [Makefile](../../Makefile)); se o secret não existir, o build preserva o hash padrão sem quebrar o CI.

### 3.3 Secrets da API Partner Center (`deploy_microsoft_store`)
- `MSSTORE_TENANT_ID`: ID do diretório (locatário) Microsoft Entra ID.
- `MSSTORE_CLIENT_ID`: ID do aplicativo (Service Principal) com função **Gerenciador (Manager)** no Partner Center.
- `MSSTORE_CLIENT_SECRET`: segredo do aplicativo Entra ID.
- `MSSTORE_APP_ID`: Store ID (`9N...`) do aplicativo no Partner Center.
- `MSSTORE_PUBLISH_MODE` *(opcional)*: modo padrão em tags (`draft` ou `commit`, fallback `draft`).

> Caso qualquer um dos quatro segredos `MSSTORE_*` esteja ausente no job `deploy_microsoft_store`, a etapa registra aviso e encerra com código `0`, mantendo os artefatos `.exe` e `.msix` já gerados intactos.

---

## 4. Fluxo Ponta a Ponta (Partner Center + Azure Blob)

```mermaid
sequenceDiagram
    autonumber
    participant GHA_Build as Job 1: build (Windows)
    participant GHA_Store as Job 2: deploy_microsoft_store (Ubuntu)
    participant Entra as Microsoft Entra ID
    participant StoreAPI as Partner Center API v1.0
    participant Blob as Azure Blob Storage

    GHA_Build->>GHA_Store: Artefato msix-store-package (ShortsFactoryAI_vX.Y.Z.msix + store_release_notes.txt)
    GHA_Store->>GHA_Store: validate_msix_archive() + load_release_notes()
    GHA_Store->>Entra: POST /oauth2/token (client_credentials)
    Entra-->>GHA_Store: Bearer access_token
    GHA_Store->>StoreAPI: GET /v1.0/my/applications/{appId}
    opt --delete-pending e existe pendente
        GHA_Store->>StoreAPI: DELETE .../submissions/{pendingId}
    end
    GHA_Store->>StoreAPI: POST /v1.0/my/applications/{appId}/submissions
    StoreAPI-->>GHA_Store: Submissao clonada (id + fileUploadUrl)
    GHA_Store->>GHA_Store: mutate_submission_payload() + build_upload_zip(ZIP_STORED)
    GHA_Store->>StoreAPI: PUT .../submissions/{id}
    GHA_Store->>Blob: Upload .zip em blocos paralelos (4 MB)
    alt Erro no PUT ou Blob Upload antes do commit
        GHA_Store->>StoreAPI: DELETE .../submissions/{id} (rollback best-effort)
    end
    alt mode == commit
        GHA_Store->>StoreAPI: POST .../submissions/{id}/commit
        GHA_Store->>StoreAPI: GET .../submissions/{id}/status (polling ate sair de PendingCommit/CommitStarted)
    end
```

---

## 5. Travas de Segurança e Regras em `publish_store.py`

Todas as regras abaixo estão implementadas em [publish_store.py](../../packaging/msix/publish_store.py) e cobertas pela suíte [test_publish_store.py](../../packaging/msix/test_publish_store.py):

1. **`validate_msix_archive(msix_path)`:**
   - Verifica existência do `.msix` e presença de `AppxManifest.xml` dentro do arquivo ZIP.
   - Exige `<Identity Name="..." Publisher="..." Version="..." />` válido, **rejeitando explicitamente**:
     - Qualquer placeholder no formato `__[A-Z0-9_]+__` (`__IDENTITY_NAME__`, etc.);
     - Publisher contendo o GUID dummy `00000000-0000-0000-0000-000000000000`;
     - Versão fora do padrão estrito **`^\d+\.\d+\.\d+\.0$`** (4º octeto obrigatoriamente `0`).
2. **Diagnóstico HTTP (`_raise_for_status`):**
   - Todas as chamadas REST (`OAuth2`, `GET application`, `POST submissions`, `PUT`, `DELETE`, `POST commit`, `GET status`) passam por `_raise_for_status(resp, context)`, incluindo código HTTP e até 1000 caracteres do corpo JSON de erro do Partner Center.
3. **Mutação segura do payload (`mutate_submission_payload` & `resolve_unique_package_filename`):**
   - Marca pacotes antigos em `applicationPackages` como `PendingDelete` e adiciona o novo pacote como `PendingUpload`.
   - `resolve_unique_package_filename` detecta colisões de `fileName` (case-insensitive) entre o novo pacote e entradas `PendingDelete` (disambiguando com sufixo `_r2`, `_r3`... tanto no JSON quanto no `arcname` interno do `.zip` enviado ao Azure Blob).
   - Atualiza `baseListing.releaseNotes` (até 1500 caracteres) em **todos os idiomas configurados** em `listings` (`pt-br`, `en-us`, etc.).
   - Preserva integralmente listagens, capturas, classificação etária, privacidade e **`notesForCertification`** (chave de licença de teste da Política 10.8.1).
4. **Empacotamento sem dupla compressão (`build_upload_zip`):**
   - Usa `zipfile.ZIP_STORED` (`.msix` já é comprimido) e envia em blocos paralelos (`max_block_size = 4 MB`, `max_concurrency = 4`) via `azure.storage.blob.BlobClient`.
5. **Polling de status e detecção de falhas (`_poll_submission_status`):**
   - Monitora `/status` enquanto o estado for `PendingCommit` ou `CommitStarted`.
   - Lança `RuntimeError` detalhado (expondo `statusDetails.errors`) ao encontrar **`CommitFailed`**, **`PreProcessingFailed`**, **`CertificationFailed`**, **`ReleaseFailed`**, **`Canceled`** ou qualquer status terminado em `Failed`.
6. **Submissões pendentes & rollback pré-commit:**
   - Por padrão, `assert_no_pending_submission` aborta se já houver uma `pendingApplicationSubmission` ativa.
   - A flag `--delete-pending` permite remover automaticamente a submissão pendente anterior antes de clonar uma nova.
   - Se o `PUT` do payload ou o upload para o Azure Blob falhar antes do `/commit`, `_delete_submission_best_effort` tenta apagar o rascunho recém-criado para não deixar o Partner Center travado.

---

## 6. Referência CLI, Testes e Manutenção

### 6.1 Comandos Utilitários (`publish_store.py`)
```bash
# 1. Smoke test de autenticacao OAuth2 + permissao Manager (somente leitura)
python packaging/msix/publish_store.py --check-auth

# 2. Validacao local sem rede (AppxManifest, mutacao multi-idioma, ZIP_STORED)
python packaging/msix/publish_store.py --msix ShortsFactoryAI_v3.3.6.msix --release-notes store_release_notes.txt --dry-run

# 3. Inspecionar ou enviar /commit para uma submissao pendente existente
python packaging/msix/publish_store.py --inspect-pending
python packaging/msix/publish_store.py --commit-pending --poll-seconds 300

# 4. Publicar substituindo rascunho pendente anterior
python packaging/msix/publish_store.py --msix ShortsFactoryAI_v3.3.6.msix --release-notes store_release_notes.txt --mode draft --delete-pending
```

### 6.2 Testes Automatizados
```bash
pytest packaging/msix/test_publish_store.py tests/test_store_compliance_audit.py -v
```

### 6.3 Rotina de Manutenção
- Rotacionar `MSSTORE_CLIENT_SECRET` no Microsoft Entra ID antes da data de expiração.
- Garantir que cada nova tag `vX.Y.Z` (ou `msix_version`) produza um número `X.Y.Z.0` estritamente maior que o pacote publicado na Microsoft Store.
