# SignaFree: Estado del Proyecto, CI y Plan de Accion

> Actualizado tras el cierre de los tres P1 del RFC (aprobaciones, evidencia de deploy/rollback, validacion en pull_request).
> Shell: PowerShell (Windows). Raiz del monorepo: `signafree-local`. Rama principal: `main`.

## 1. Resumen ejecutivo

| Area | Estado |
|---|---|
| Repositorio / monorepo | OK, resuelto |
| Workflow CI (`ci-validation.yml`) | OK, verificado en `pull_request` |
| Pruebas (210 pytest, 14 Playwright, 74 Karma) | OK, confirmadas en CI |
| Aprobacion humana del RFC | OK, registrada (PR #4) |
| Evidencia de deploy local y rollback | OK, versionada (PR #5) |
| Validacion en `pull_request` | OK, verificada (PR #4) |
| Auditoria de dependencias | OK, con excepciones documentadas |
| Workflow `security-audit` | OK, activo y en verde |
| Remediacion backend | OK, tandas 1-4 aplicadas, ~45 excepciones documentadas |
| Linters (ESLint, Ruff) | PENDIENTE (P2) |
| SemVer `v0.1.0` | PENDIENTE (P2) |

## 2. Cerrado (P1)

### Aprobaciones del RFC
- Commit `dcd4a8b` (PR #4).
- Aprobador unico: Sebastian Vilchez (producto y BD).
- Fecha UTC registrada en `docs/cambios/RFC-proyecto.md`.

### Evidencia de deploy y rollback
- `docs/cambios/evidencia/deploy-1.txt` (2.846 bytes): deploy B, `previousTag=A`.
- `docs/cambios/evidencia/deploy-2.txt` (1.455 bytes): deploy D, `previousTag=A`.
- `docs/cambios/evidencia/rollback-manual.txt` (2.023 bytes): rollback D -> A, healthchecks 200.
- Sin credenciales en los transcripts (verificado con `Select-String`).
- Detalle en RFC, seccion "Evidencia de despliegue y rollback".

### Validacion en pull_request
- PR #4 corrio `CI local SignaFree/validate` en 5 m 13 s (verde).
- PR #5 corrio los tres workflows (audit x2 + CI local, verdes).

### Auditoria de dependencias
- Frontend: 12 vulnerabilidades runtime, todas cubiertas por la lista de excepciones (`@angular/*`, `jspdf`, `xlsx`, `brace-expansion`, `minimatch`).
- `brace-expansion` y `minimatch` remediados via `npm audit fix` no-breaking.
- Excepciones verificadas contra `src` en `docs/cambios/evidencia/audit-frontend-excepciones.md`.
- Workflow `security-audit.yml` activo: falla solo ante criticas/altas fuera de la lista.

### Angular 19.x: sin parche en la serie
- Ultima version publicada de la serie 19: **19.2.25** (la 19.2.26 del documento anterior no existe).
- Todos los avisos se documentan como excepcion, con migracion mayor planificada aparte (19 -> 20 -> 21 -> 22).
- Avisos de `HttpTransferCache` no aplican: `angular.json` no contiene `ssr`, `server`, `prerender` ni `platform-server`.

### jspdf y xlsx: excepciones verificadas
- jspdf: no hay `doc.html()` en `src`; el vector no se ejerce.
- xlsx: solo `json_to_sheet`, `book_new`, `book_append_sheet`, `writeFile`; sin `read` ni `readFile`, el vector no se ejerce.

## 3. Pendientes (P2 / P3)

### P2: backend
- Reducido de 143 a ~45 vulnerabilidades.
- Parches aplicados (tandas 1-4): python-multipart, python-dotenv, jinja2, opencv-python, tqdm, python-jose, protobuf, requests, urllib3, matplotlib, httplib2, Pillow.
- Excepciones documentadas en `docs/cambios/evidencia/audit-backend-excepciones.md`:
  - `fastapi`/`starlette`/`anyio`: migracion mayor aparte.
  - `Pillow`: 22 CVE residuales requieren Python 3.11+.
  - `protobuf`: PYSEC-2026-1805 requiere mediapipe mas nuevo.
  - `pytest` y `aiosmtplib`: tandas futuras (alto riesgo de ruptura).
  - `ecdsa`: sin fix upstream.

### P2: linters
- Frontend: Angular ESLint (`ng add @angular-eslint/schematics@19`).
- Backend: Ruff (`ruff check .`, `ruff format --check .`).
- Introducir primero en modo informativo (`|| true`) y quitar el `|| true` cuando el codigo este limpio.

### P2: SemVer
- Etiquetar `v0.1.0` cuando backend este remediado y `main` estable.

### P3
- Changelog automatico desde PRs (`.github/release.yml`).
- Notificaciones (Slack/Discord/Teams).
- Hooks de pre-commit.

## 4. Referencias

- `docs/cambios/RFC-proyecto.md` — RFC con aprobaciones y evidencia.
- `docs/cambios/evidencia/audit-frontend-antes.txt` — auditoria previa.
- `docs/cambios/evidencia/audit-frontend-excepciones.md` — excepciones documentadas.
- `docs/cambios/evidencia/deploy-1.txt`, `deploy-2.txt`, `rollback-manual.txt` — transcripts.
- `.github/workflows/security-audit.yml` — job de auditoria.

## 5. Limpieza local

- Contenedores `ci-test-*` detenidos con `docker compose -p ci-test-localdeploy down` (sin `-v`).
- Artefactos contaminados del intento previo del PR #2 apartados en `automatizacion/_stale_2026-10-22/` (ignorado por `.gitignore`).
- `signafree-local-*` (dev) intactos.