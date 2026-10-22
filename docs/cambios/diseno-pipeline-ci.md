# Diseño del pipeline CI

## Repositorio y eventos

El workspace contiene dos repositorios Git independientes: `signaFree-frontend-v2` y `signafree_backend`; la raíz no tiene `.git`. El workflow nuevo está pensado para una futura raíz versionada que incluya ambos directorios. Se dispara en `push` y `pull_request` a `main` o `master`, valida únicamente y no despliega. El workflow existente del frontend sigue perteneciendo a su repositorio independiente.

En local se dispara manualmente desde PowerShell:

```powershell
.\automatizacion\ci-local.ps1
```

No se integra aún a un hook ni se activa al hacer commit.

## Etapas

```mermaid
flowchart LR
    A[Push o Pull Request / PowerShell local] --> B[Validar Compose]
    B --> C[Construir imágenes CI aisladas]
    C --> D[PostgreSQL 16: esquema sin datos y roles]
    D --> E[Arrancar API FastAPI]
    E --> F[Healthcheck /health]
    F --> G[Backend: compileall + pip check + pytest]
    F --> H[Frontend: npm ci + build Angular]
    H --> I[Karma/Jasmine headless]
    H --> J[Playwright e2e]
    G --> K[Resultado CI y evidencia]
    I --> K
    J --> K
```

## Herramientas y contención

- Docker Compose y `automatizacion/docker-compose.ci.yml`: servicios aislados, proyecto aleatorio `ci-test-*`, etiqueta de imágenes por ejecución, base `signafree_ci`, volumen propio y sin puertos anfitrión.
- [`automatizacion/Dockerfile.ci`](../../automatizacion/Dockerfile.ci): Node 20 para Angular; imagen Playwright 1.64 para navegador; Python 3.10 para los paquetes fijados y pytest.
- Angular CLI ejecuta el build; Karma/Jasmine ejecuta los tests unitarios; Playwright ejecuta los specs e2e existentes. Las tres etapas de frontend se intentan por separado incluso si una falla, y la etapa retorna error agregado.
- `compileall`, `pip check` y `pytest -q` verifican sintaxis, consistencia de dependencias y pruebas backend.
- PostgreSQL se inicializa con roles exclusivamente CI; el backend crea el esquema desde los modelos SQLAlchemy y luego se ejecuta `02_roles_permisos.sql`. El dump `esquema_signafree.sql` no se monta porque le faltan tablas requeridas por el script de permisos. No se monta ningún backup con datos.
- El build de validación desactiva la optimización Angular para no depender de descargar fuentes Google externas; comprueba compilación y tests, pero la imagen local no equivale a un build optimizado para producción. El Dockerfile existente no se altera.
- Healthcheck API llama a `/health`; el frontend se prueba a través de Caddy y `BASE_URL=http://web:80`.
- GitHub Actions solo valida en runner Linux; no accede a secretos locales ni hace deploy.

## Limitaciones conocidas

No hay script ESLint/Prettier, target `ng lint` ni linter Python declarado; el pipeline no finge que compileall sea lint. El análisis de vulnerabilidades de dependencias no se ejecuta hasta seleccionar y configurar una herramienta. El workflow raíz no se activará hasta que la raíz sea un repositorio Git. Si Karma/Chrome no inicia en el contenedor, debe resolverse explícitamente antes de aprobar; no se omite la etapa.

El build de validación produjo una advertencia de bundle inicial de 9.90 MB (umbral de advertencia 6 MB) y advertencias en estilos mayores a 10 KB. La configuración desactiva optimización Angular debido a la descarga de Google Fonts; el resultado no es el tamaño comparable al build optimizado de producción.
