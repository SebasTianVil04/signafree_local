# SignaFree 🚀

Monorepo oficial del proyecto **SignaFree**, que incluye el frontend (Angular), el backend (FastAPI/Python) y los scripts de automatización, despliegue y CI/CD.

## 📋 Prerrequisitos

*   **Sistema Operativo:** Windows (los scripts están diseñados para PowerShell).
*   **Docker Desktop:** Requerido para base de datos, entorno de desarrollo y CI local.
*   **Node.js 20:** Para el frontend.
*   **Python 3.11:** Version oficial del backend en Docker. La ejecucion local manual puede usar Python 3.11.
*   **Git:** Para el control de versiones.

## 📂 Estructura del Proyecto

*   `signaFree-frontend-v2/`: Aplicación web Angular 19.
*   `signafree_backend/`: API REST (FastAPI, SQLAlchemy, PostgreSQL).
*   `automatizacion/`: Scripts de CI local, despliegue y rollback.
*   `docs/cambios/`: Documentación, RFC y evidencias.

## 🛠️ Instalación y Configuración Local

### Variables de Entorno (.env)

Por seguridad, las credenciales reales **no** se suben al repositorio.

1. En la raíz del proyecto, verás un archivo de plantilla llamado `.env.backend.example`.
2. Haz una copia de ese archivo y renómbrala a `.env.backend`:

    cp .env.backend.example .env.backend

3. Abre tu nuevo archivo `.env.backend` y rellena cada variable con tus credenciales locales.

Variables adicionales obligatorias:

- Base local: `POSTGRES_PASSWORD`.
- Monitoreo: copia `.env.monitoring.example` a `.env.monitoring` y define `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`, `POSTGRES_EXPORTER_DSN`; las variables SMTP son opcionales.
- Pruebas de carga: copia `.env.locust.example` a `.env.locust` y define `LOCUST_TEST_EMAIL` y `LOCUST_TEST_PASSWORD`.

### Backend (Python)
> ⚠️ **IMPORTANTE:** Instala PyTorch antes de instalar el resto de dependencias.

    cd signafree_backend
    py -3.10 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    
    # 1. Instalar PyTorch (Soporte CPU)
    pip install torch==2.1.2+cpu torchvision==0.16.2+cpu --extra-index-url https://download.pytorch.org/whl/cpu
    
    # 2. Instalar el resto de dependencias
    pip install -r requirements.txt

### Frontend (Angular)

    cd signaFree-frontend-v2
    npm ci

## 🚀 Cómo Ejecutar el Proyecto

### Opción A: Entorno de Desarrollo con Docker (Recomendado)
Desde la raíz del proyecto:

    docker compose up -d

*   **Frontend:** http://localhost:8080
*   **Backend API:** http://localhost:8001/health

### Opción B: Ejecución Manual
1. Levanta solo la base de datos: `docker compose up -d db`
2. **Backend:** `cd signafree_backend`, activa tu `.venv` y ejecuta `uvicorn app.main:app --reload --port 8001`
3. **Frontend:** `cd signaFree-frontend-v2` y ejecuta `npm start`

## 🧪 Pruebas y CI Local
Para ejecutar las pruebas (210 pytest, 74 Karma, 14 Playwright):

    .\automatizacion\ci-local.ps1

## 📦 Despliegue y Rollback Local
**Desplegar:**

    .\automatizacion\deploy-local.ps1

**Revertir:**

    .\automatizacion\rollback-manual.ps1

## 🤝 Contribución
Usa Conventional Commits (`feat:`, `fix:`, `docs:`). Asegúrate de que el CI local esté en verde antes de abrir un Pull Request.

## Operación y continuidad

- [Monitoreo: indicadores y umbrales](docs/monitoreo/matriz-indicadores-umbrales.md)
- [Monitoreo: política de eventos](docs/monitoreo/politica-gestion-eventos.md)
- [Monitoreo: flujo de alertas](docs/monitoreo/flujo-alertas.md)
- [Incidentes: procedimiento](docs/incidentes/procedimiento-incidentes.md)
- [Incidentes: matriz P1-P4](docs/incidentes/matriz-priorizacion-p1-p4.md)
- [Incidentes: escalamiento](docs/incidentes/flujo-escalamiento.md)
- [Incidentes: SLA](docs/incidentes/sla.md)
- [Incidentes: KPIs](docs/incidentes/registro-kpis.md)
- [Continuidad: DRP](docs/continuidad/drp.md)
- [Continuidad: riesgos y activos](docs/continuidad/matriz-riesgos-activos.md)
- [Continuidad: RTO/RPO](docs/continuidad/rto-rpo.md)
- [Continuidad: respaldo 3-2-1](docs/continuidad/plan-respaldos-3-2-1.md)
- [Continuidad: restauración](docs/continuidad/procedimiento-restauracion.md)
- [APF3](docs/apf3/observaciones.md)
- [Evidencias de calidad y producción](docs/calidad/evidencias-produccion.md)
