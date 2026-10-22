# SignaFree 🚀

Monorepo oficial del proyecto **SignaFree**, que incluye el frontend (Angular), el backend (FastAPI/Python) y los scripts de automatización, despliegue y CI/CD.

## 📋 Prerrequisitos

*   **Sistema Operativo:** Windows (los scripts están diseñados para PowerShell).
*   **Docker Desktop:** Requerido para base de datos, entorno de desarrollo y CI local.
*   **Node.js 20:** Para el frontend.
*   **Python 3.10:** Para el backend.
*   **Git:** Para el control de versiones.

## 📂 Estructura del Proyecto

*   `signaFree-frontend-v2/`: Aplicación web Angular 19.
*   `signafree_backend/`: API REST (FastAPI, SQLAlchemy, PostgreSQL).
*   `automatizacion/`: Scripts de CI local, despliegue y rollback.
*   `docs/cambios/`: Documentación, RFC y evidencias.

## 🛠️ Instalación y Configuración Local

### Backend (Python)
> ⚠️ **IMPORTANTE:** Instala PyTorch antes de instalar el resto de dependencias.

```powershell
cd signafree_backend
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 1. Instalar PyTorch (Soporte CPU)
pip install torch==2.1.2+cpu torchvision==0.16.2+cpu --extra-index-url https://download.pytorch.org/whl/cpu

# 2. Instalar el resto de dependencias
pip install -r requirements.txt