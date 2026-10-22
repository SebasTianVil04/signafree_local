# Herramientas seleccionadas

| Herramienta | Uso en la propuesta | Justificación |
|---|---|---|
| Docker Compose | Orquestar PostgreSQL, API, Caddy, pruebas y despliegue local | Ya es la forma de ejecución del proyecto; los archivos nuevos usan proyectos, volúmenes y puertos propios |
| Dockerfile multi-stage CI | Construir frontend y backend sin alterar Dockerfiles existentes | Reutiliza Node, Angular, Python, Playwright y dependencias detectadas |
| PowerShell | `ci-local.ps1`, `deploy-local.ps1` y `rollback-manual.ps1` | Sistema detectado: Windows; scripts no requieren shell Unix |
| npm ci / Angular CLI | Instalar desde package-lock y compilar Angular | Scripts build/test y lockfile existen; el build aislado desactiva optimización que requiere red para descargar Google Fonts |
| Karma/Jasmine | Unit tests Angular | Configurados en `angular.json` y manifests; Karma usa Chrome headless en la imagen de pruebas |
| Playwright | Pruebas e2e | Dependencia, configuración, tests y workflow existentes |
| pytest | Suite backend | Requerimiento, `pytest.ini`, fixtures y pruebas existentes |
| `compileall` / `pip check` | Sintaxis Python y consistencia del entorno | Vienen con Python/pip y no se presentan como análisis de estilo |
| GitHub Actions | Validación remota en push y pull request | Hay un workflow de Playwright preexistente; la propuesta lo complementa, sin deploy |
| PostgreSQL `pg_dump` | Respaldo previo en formato custom | Base PostgreSQL ya utilizada por el proyecto; backup guardado en `automatizacion/backups/` |

## Herramientas no seleccionadas todavía

- ESLint/Angular ESLint, Prettier, Ruff, Flake8, mypy y SonarQube: no se encontraron configurados; requieren selección, configuración y aprobación aparte.
- npm audit, pip-audit o un scanner: deben incorporarse como etapa independiente luego de decidir política de severidad y excepciones. No se reporta auditoría automática hoy.
- Notificaciones externas: no hay servicio/canal configurado y no se añaden credenciales ni dependencias.
- Versionado automático/changelog: se recomienda acordar SemVer y plantilla de changelog; no se automatiza mientras los repositorios independientes carezcan de convención única.
- Hooks: no se instalan ni se activan automáticamente.
