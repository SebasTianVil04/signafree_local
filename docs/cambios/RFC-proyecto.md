# RFC: automatización local de cambios e integración continua

## Datos de control

| Campo | Valor |
|---|---|
| Tipo | Normal |
| Estado | Propuesta para validación |
| Responsable | Responsable técnico/DevOps del proyecto |
| Aprobador | Propietario del producto y responsable de la base de datos |
| Entorno | Docker Compose local; CI remoto solo valida |

## Diagnóstico con evidencia

- El directorio de trabajo no es un repositorio Git; contiene dos repositorios independientes, ambos en `master`. El frontend está una confirmación por delante de `origin/master`; el backend está sincronizado con `origin/master`. Los mensajes recientes contienen tanto versiones fechadas como prefijos convencionales (`fix:` y `fix(seed):`); no hay una convención única demostrada.
- Frontend: Angular 19, TypeScript, npm y Node 20 en su Dockerfile. El manifiesto [`signaFree-frontend-v2/package.json`](../../signaFree-frontend-v2/package.json) define `build`, `test`, `start` y `watch`; no define `lint`. Angular CLI y Karma/Jasmine están en `angular.json`; Playwright 1.64 está en el manifiesto y en `playwright.config.ts`.
- Backend: FastAPI, Python, SQLAlchemy, Alembic y PostgreSQL 16. [`signafree_backend/requirements.txt`](../../signafree_backend/requirements.txt) incluye pytest y pytest-asyncio, pero no declara Ruff, Flake8, mypy ni pip-audit. La configuración de pytest apunta a `signafree_backend/test`.
- Compose actual [`docker-compose.yml`](../../docker-compose.yml): servicios `db`, `backend`, `web`, `tunnel` y `playwright` bajo el perfil `test`; PostgreSQL publica solo su red Compose, y el frontend publica `127.0.0.1:8080`. `pgdata`, archivos, modelos y caché Playwright son volúmenes nombrados. PostgreSQL tiene healthcheck; el backend expone `/health` en el puerto interno 8001 pero no tiene healthcheck Compose.
- El backend incluye `app.get("/health")` en `signafree_backend/app/main.py`; el Caddyfile local enruta `/api/*`, `/health` y `/archivos/*` al backend.
- Pruebas observadas: 74 archivos Angular `*.spec.ts`, 7 módulos `test_*.py` en el backend y 2 specs Playwright. Los archivos de evidencia existentes indican 203 pruebas pytest y 14 Playwright aprobadas en ejecuciones previas; son evidencia histórica, no una ejecución de esta propuesta. Existe `signafree_backend/htmlcov/`, pero no se fijó una cifra de cobertura reproducible durante este diagnóstico.
- Ejecución de validación aislada de esta propuesta: backend 210 passed y Playwright 14 passed; la suite Angular Karma detectó errores preexistentes en `clase.service.spec.ts` (importa `ClaseService`, mientras el servicio exporta `ClasesService`) y en la ruta del script jQuery usada por Karma. El pipeline devuelve error con estos tests; no los oculta ni altera los archivos originales.
- La compilación frontend de validación completó con advertencias de presupuesto: bundle inicial de 9.90 MB frente a máximo de advertencia 6 MB y varias hojas de estilo por encima de 10 KB. La compilación CI desactiva optimización por el acceso externo a Google Fonts, por lo que el tamaño no representa un build de producción optimizado.
- Documentación existente: README independientes para frontend y backend. Hay un workflow Playwright en `signaFree-frontend-v2/.github/workflows/playwright.yml`; no integra las pruebas backend ni constituye un pipeline para la raíz, que hoy carece de `.git`.
- Backups y dumps existentes en la raíz incluyen `backup_signafree.dump`, `respaldo_antes_roles.sql`, `respaldo_db.ps1` y `backups/`. No se inspeccionaron ni se reutilizan en el pipeline.

## Descripción

Incorporar validación repetible en contenedores aislados para frontend y backend, además de un despliegue local de demostración con base de datos propia, respaldo previo, healthchecks y reversión de imagen. La propuesta no altera configuración, código, credenciales ni datos de los Compose actuales. El workflow de GitHub Actions valida únicamente y no despliega.

## Evaluación e impacto

El cambio agrega nuevas carpetas `automatizacion/`, `docs/cambios/` y `.github/`. El pipeline monta como solo lectura el esquema SQL estructural existente y el script de permisos para crear una base CI nueva; la base CI usa volumen Compose con nombre propio, sin publicar puerto. El despliegue local separado usa puertos 18080 y 18001, volúmenes con prefijo de proyecto y credenciales exclusivas de prueba. No toma ni copia el `.env` actual.

La automatización backend requiere Python 3.10, alineado con los paquetes fijados y distinto del Python 3.11 descrito por el Dockerfile actual. La base CI se construye inicialmente con los modelos SQLAlchemy de la aplicación y después aplica el script de permisos existente en el orden requerido. El dump `esquema_signafree.sql` no se usa: la validación aislada confirmó que no incluye `tickets_soporte`, que sí es requerida por `02_roles_permisos.sql`. Las pruebas backend se ejecutan contra la base CI, no contra la base local existente. La compilación y pruebas consumen recursos y necesitan descargar dependencias e imágenes.

## Riesgos y controles

| Riesgo | Control |
|---|---|
| Confusión con el Compose actual | Nombre de proyecto `ci-test-*`, puertos separados y volúmenes propios |
| Datos reales incluidos accidentalmente en un dump | No se monta dump ni backup existente; PostgreSQL se crea desde cero y SQLAlchemy genera el esquema en el volumen nuevo |
| Credenciales de test confundidas con secretos reales | Valores CI identificados como exclusivos de prueba; nunca se carga `.env` |
| Fallo de test por configuración existente incompleta | Fallar explícitamente y conservar logs; no presentar resultado exitoso alternativo |
| Rollback de aplicación incompatible con migración de datos | Restaurar imagen anterior automáticamente, pero no restaurar la BD sin aprobación humana |
| No hay lint configurado | Marcar la limitación; no simular lint con compilación |
| GitHub Actions no se activa desde la raíz actual | La raíz no es Git; el workflow es opcional hasta consolidar o alojar esta estructura como repositorio |

## Plan de implementación

1. Revisar este RFC y aprobar el aislamiento de la base de datos y el alcance de pruebas.
2. Validar la configuración Compose y las imágenes nuevas con `automatizacion/ci-local.ps1`.
3. Ejecutar las pruebas frontend y backend dentro del proyecto Compose `ci-test-*`.
4. Si se aprueba la demostración local, ejecutar `automatizacion/deploy-local.ps1`; verificar los endpoints 18080 y 18001 y el dump creado antes de construir/desplegar.
5. Integrar el workflow solo cuando el repositorio anfitrión contenga la raíz y los dos componentes.
6. Registrar resultados, aprobación, versión e incidencias en la solicitud RFC.

## Plan de reversión

`automatizacion/deploy-local.ps1` registra la etiqueta de la versión anterior y hace `pg_dump` en formato custom antes de construir y cambiar backend/frontend. Ante fallo de healthcheck vuelve automáticamente a la imagen etiquetada anterior; no restaura datos automáticamente. `automatizacion/rollback-manual.ps1` permite seleccionar la versión anterior u otra etiqueta local. Para recuperar datos, primero se restaura el backup en una base nueva de revisión; reemplazar la base activa requiere aprobación explícita del responsable de datos.

## Evidencias esperadas

- Salida de `docker compose config --quiet` para ambos Compose nuevos.
- Build correcto de los targets backend/frontend.
- Resultado y conteo de `pytest`, Karma/Jasmine y Playwright.
- API `GET /health` con HTTP 200 y JSON de estado saludable.
- Frontend `GET /` con HTTP 200.
- Dump PostgreSQL distinto de cero bytes y etiqueta actual/anterior registrada.
- Git status sin cambios en archivos preexistentes; los artefactos añadidos aparecen como nuevos.

## Aprobaciones

| Rol | Nombre | Fecha (UTC) | Decisión |
|---|---|---|---|
| Responsable de producto | Sebastian Vilchez | 2026-10-22T14:03:14Z | Aprobado |
| Responsable de la base de datos | Sebastian Vilchez | 2026-10-22T14:03:14Z | Aprobado |

## Evidencia de despliegue y rollback

Fecha de ejecucion: 2026-10-22 (UTC). Proyecto aislado: `ci-test-localdeploy`.

### Secuencia de releases

| # | Etiqueta | Backup | Transcript |
|---|---|---|---|
| Setup (sin captura) | `release-20261022141958-7131a1` (A) | 200.347 B | — |
| Deploy capturado 1 | `release-20261022142416-1eebb5` (B) | 200.347 B | `deploy-1.txt` |
| Deploy capturado 2 | `release-20261022142834-39d2ea` (D) | 200.347 B | `deploy-2.txt` |
| Rollback final (D -> A) | `release-20261022141958-7131a1` | — | `rollback-manual.txt` |

### Estado final tras rollback

- `currentTag`: `release-20261022141958-7131a1`
- `previousTag`: `release-20261022142834-39d2ea`
- Contenedores: backend (healthy), web (up), db (healthy) en puertos 18001 y 18080.
- `GET http://127.0.0.1:18001/health`: 200, `{"estado":"saludable","version":"2.0.0"}`.
- `GET http://127.0.0.1:18080/`: 200.
- Restauracion de BD: no ejecutada en el rollback (solo se revierte la imagen; el dump queda disponible en `automatizacion/backups/`).

### Transcripts versionados

- `docs/cambios/evidencia/deploy-1.txt` (2.846 bytes)
- `docs/cambios/evidencia/deploy-2.txt` (1.455 bytes)
- `docs/cambios/evidencia/rollback-manual.txt` (2.023 bytes)

Ningun transcript contiene credenciales (verificado con `Select-String` sobre `password|secret|token|...`).
