# Matriz de automatización

| Actividad | Fase | Estado actual | Se puede automatizar | Cómo (compatible con Docker local) | Esfuerzo | Impacto | Prioridad |
|---|---|---|---|---|---|---|---|
| Instalación frontend | CI | Parcial | Sí | `npm ci` desde `package-lock.json` en Dockerfile CI | Bajo | Alto | P1 |
| Instalación backend | CI | Parcial | Sí | `pip install -r requirements.txt` en imagen CI Python 3.10 | Medio | Alto | P1 |
| Compilación Angular | CI | Parcial | Sí | `npm run build` en imagen Node 20 | Bajo | Alto | P1 |
| Sintaxis Python/consistencia de paquetes | CI | Manual | Sí | `compileall` y `pip check` dentro del contenedor | Bajo | Medio | P1 |
| Lint/estilo frontend | CI/calidad | No | Parcial | Agregar Angular ESLint y Prettier; no existe script o target actual | Medio | Medio | P2 |
| Lint/estilo backend | CI/calidad | No | Parcial | Elegir Ruff y fijar reglas/configuración; hoy no está instalado | Bajo | Medio | P2 |
| Pruebas unitarias frontend | CI | Parcial | Sí | 74 specs Angular/Karma/Jasmine con Chrome headless en imagen Playwright | Medio | Alto | P1 |
| Pruebas backend | CI | Parcial | Sí | `pytest -q` con PostgreSQL 16, esquema/roles aislados y reporte conservado | Medio | Alto | P1 |
| Pruebas e2e | CI | Parcial | Sí | 2 specs Playwright, Caddy y API en red Compose sin puertos host | Bajo | Alto | P1 |
| Análisis estático/calidad | CI | No | Parcial | Añadir ESLint/Ruff; SonarQube solo si se aprueba el costo/servidor | Medio | Medio | P2 |
| Auditoría de dependencias | CI | Manual/no automatizada | Sí | Definir política y agregar npm audit y herramienta Python como job | Bajo | Alto | P2 |
| Validación de commits | Control de cambios | Parcial | Parcial | Reglas de PR y validaciones; hooks locales opcionales, no activados | Bajo | Medio | P2 |
| Validación de Pull Requests | CI | Parcial | Sí | Workflow nuevo en raíz cuando esta sea repositorio integrado | Medio | Alto | P1 |
| Versionado de release | Cambios | Manual/inconsistente | Parcial | Acordar SemVer para los dos repositorios y etiquetar imágenes locales | Medio | Medio | P2 |
| Changelog | Cambios/documentación | Manual/no evidenciado | Sí | Plantilla PR/RFC y generación a partir de releases luego de acordar convención | Bajo | Medio | P3 |
| Construcción de imágenes Docker | CI | Parcial | Sí | Multi-stage Dockerfile CI y etiquetas únicas por release | Medio | Alto | P1 |
| Levantar entorno | Implementación | Automatizado parcialmente | Sí | Compose existente; Compose aislado nuevo para CI y demostración local | Bajo | Alto | P1 |
| Apagar entorno | Operación | Manual | Sí | `docker compose stop` solo para servicios del proyecto de pruebas | Bajo | Medio | P2 |
| Healthchecks | Verificación | Parcial | Sí | PostgreSQL existente; nuevo healthcheck backend y comprobación web HTTP | Bajo | Alto | P1 |
| Despliegue local | Implementación | Manual vía Compose | Sí | `deploy-local.ps1`, tags inmutables, puertos 18080/18001 y comprobación | Medio | Alto | P1 |
| Rollback local de imagen | Reversión | Manual/no automatizado | Sí | Rollback automático tras healthcheck fallido y script manual por etiqueta | Medio | Alto | P1 |
| Backup previo de base | Gestión de riesgo | Parcial | Sí | `pg_dump -Fc` del DB del stack `ci-test-localdeploy` antes del deploy | Medio | Alto | P1 |
| Restauración de datos | Reversión | Manual | Parcial | Restaurar primero a BD nueva; la sustitución de activa requiere aprobación humana | Medio | Crítico | P1 |
| Generación documental | Documentación | Manual | Parcial | Plantillas RFC/PR; generación automática de changelog pendiente | Bajo | Bajo | P3 |
| Notificaciones | Cierre/trazabilidad | Manual | Parcial | Acciones GitHub pueden anotar resultado; canal externo requiere decisión/secretos | Medio | Bajo | P3 |
| Registro de cambio y evidencia | Solicitud/cierre | Parcial | Sí | RFC, PR, ejecuciones Actions, logs, tags y state/backups locales | Bajo | Alto | P1 |
| Aprobación de cambios normales | Aprobación | Manual | No | Requiere juicio y responsabilidad humana; exigir aprobación en PR/RFC | Bajo | Crítico | P1 |

## No conviene automatizar sin una aprobación

- Aprobación final de un cambio normal, aceptación de impacto y ventana: una regla automática no conoce las prioridades operativas.
- Clasificación de emergencia y decisión de restaurar/cambiar datos: se puede sugerir con un checklist, pero debe decidir el responsable.
- Cierre de cambio cuando se detecta degradación, o aceptación de excepciones de seguridad: requiere evaluación y comunicación.
- Borrado de volúmenes/backups e imágenes locales: no se automatiza para evitar pérdida de datos.
