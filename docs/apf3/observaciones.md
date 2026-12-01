# Levantamiento de observaciones APF3

## Tabla Observación → Acción → Estado

| Observación | Acción aplicada | Estado | Evidencia |
|---|---|---|---|
| El repositorio necesitaba validación repetible en CI | Se agregó Compose aislado y workflow de CI | Cerrada | [.github/workflows/ci-validation.yml](/C:/Users/LENOVO/Desktop/signafree-local/.github/workflows/ci-validation.yml), [docs/cambios/diseno-pipeline-ci.md](/C:/Users/LENOVO/Desktop/signafree-local/docs/cambios/diseno-pipeline-ci.md) |
| Faltaba evidencia antes/después de dependencias vulnerables | Se documentaron auditorías y excepciones frontend/backend | Cerrada | [docs/cambios/evidencia/audit-frontend-excepciones.md](/C:/Users/LENOVO/Desktop/signafree-local/docs/cambios/evidencia/audit-frontend-excepciones.md), [docs/cambios/evidencia/audit-backend-excepciones.md](/C:/Users/LENOVO/Desktop/signafree-local/docs/cambios/evidencia/audit-backend-excepciones.md) |
| Faltaba despliegue local reversible | Se agregó deploy con backup previo y rollback automático/manual | Cerrada | [automatizacion/deploy-local.ps1](/C:/Users/LENOVO/Desktop/signafree-local/automatizacion/deploy-local.ps1), [docs/cambios/evidencia/deploy-1.txt](/C:/Users/LENOVO/Desktop/signafree-local/docs/cambios/evidencia/deploy-1.txt), [docs/cambios/evidencia/rollback-manual.txt](/C:/Users/LENOVO/Desktop/signafree-local/docs/cambios/evidencia/rollback-manual.txt) |
| Faltaban reglas y atención formal de alertas | Se agregaron reglas Prometheus y Alertmanager | Cerrada en repositorio; pendiente validar captura | [monitoreo/prometheus/rules/alerts.yml](/C:/Users/LENOVO/Desktop/signafree-local/monitoreo/prometheus/rules/alerts.yml), [docs/monitoreo/politica-gestion-eventos.md](/C:/Users/LENOVO/Desktop/signafree-local/docs/monitoreo/politica-gestion-eventos.md) |
| Falta health/readiness diferenciado | Se agregó `/ready` y healthchecks backend/Redis | Cerrada en código; pendiente evidencia runtime | [signafree_backend/app/main.py](/C:/Users/LENOVO/Desktop/signafree-local/signafree_backend/app/main.py), [docker-compose.yml](/C:/Users/LENOVO/Desktop/signafree-local/docker-compose.yml) |
| Los tickets no medían P1-P4 ni KPIs | Se agregó migración nullable, cálculo, endpoint KPI y tarjetas | Cerrada en repositorio; pendiente migración/prueba runtime | [20261129_tickets_itil.py](/C:/Users/LENOVO/Desktop/signafree-local/signafree_backend/alembic/versions/20261129_tickets_itil.py), [tickets_admin.py](/C:/Users/LENOVO/Desktop/signafree-local/signafree_backend/app/rutas/tickets_admin.py) |
| Faltaban respaldo diario y 3-2-1 externo | Se creó script 3-2-1 y tarea Windows | Cerrada en repositorio; pendiente configurar destinos y ejecutar | [scripts/backup/respaldo-3-2-1.ps1](/C:/Users/LENOVO/Desktop/signafree-local/scripts/backup/respaldo-3-2-1.ps1), [cronograma-respaldos.md](/C:/Users/LENOVO/Desktop/signafree-local/docs/continuidad/cronograma-respaldos.md) |
| Faltaba acta real de restauración | Se agregó generación automática de acta | Pendiente de confirmar por el equipo, requiere ejecución | [restaurar_prueba.ps1](/C:/Users/LENOVO/Desktop/signafree-local/restaurar_prueba.ps1) |
| Habían credenciales sensibles en monitoreo/carga | Se sustituyeron por variables obligatorias | Cerrada en archivos modificados; pendiente rotación manual | [.env.monitoring.example](/C:/Users/LENOVO/Desktop/signafree-local/.env.monitoring.example), [docker-compose.monitoring.yml](/C:/Users/LENOVO/Desktop/signafree-local/monitoreo/docker-compose.monitoring.yml), [locustfile.py](/C:/Users/LENOVO/Desktop/signafree-local/load-tests/locustfile.py) |

## Comparativo antes/después

| Área | Antes | Después | Evidencia |
|---|---|---|---|
| CI | Validaciones técnicas parciales sin workflow integral visible | Workflow push/PR con backend/frontend/Compose | [ci-validation.yml](/C:/Users/LENOVO/Desktop/signafree-local/.github/workflows/ci-validation.yml) |
| Seguridad | Credenciales de Grafana/SMTP/postgres y Locust en texto plano | Variables obligatorias y ejemplos sin valores | `.env*.example`, Compose y Locust |
| Monitoreo | Exporters/dashboards existentes | Reglas, Alertmanager, `/ready`, política y flujo | `monitoreo/`, `docs/monitoreo/` |
| Incidentes | Tickets con prioridad textual baja/media/alta/crítica | Campos P1-P4, tiempos, SLA y KPIs | Migración y endpoint `/admin/tickets/kpis` |
| Continuidad | `pg_dump` manual y rollback local | Script 3-2-1, tarea diaria, DRP y acta | `scripts/backup/`, `docs/continuidad/` |
| Respuesta de incidentes | Estados de ticket sin MTTA/MTTR | Medición y tarjetas administrativas | Servicio de tickets y frontend |

Observaciones sin evidencia verificable se mantienen como Pendiente de confirmar por el equipo y no se presentan como hechos cumplidos.
