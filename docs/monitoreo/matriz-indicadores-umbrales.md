# Matriz de indicadores y umbrales

Los valores son **PROPUESTOS – confirmar con el equipo**. Herramienta seleccionada: Prometheus, Grafana y Alertmanager.

| Servicio / indicador | Métrica o comprobación | Verde | Warning | Error/crítico | Atención propuesta |
|---|---|---|---|---|---|
| API FastAPI | `up{job="signafree-backend"}` | 1 | — | 0 por más de 1 min | P2/P1 si afecta a todos |
| API latencia | p95 FastAPI 5 min | ≤ 0.5 s | > 1 s por 5 min | > 3 s por 5 min | Desarrollo/DevOps |
| API errores | Porcentaje respuestas 5xx | < 1 % | 1–2 % | > 2 % por 5 min | Backend |
| PostgreSQL | Exporter `up` y `/ready` | Disponible | Reconexiones o 70–80 % conexiones | Caído o > 80 % conexiones | BD/DevOps |
| Redis | Ping `/ready` | Disponible | Latencia o 1 reinicio | No disponible por 1 min | Backend/DevOps |
| Frontend/Caddy | Blackbox HTTP 2xx | 200 | Fallo intermitente | 0 por 2 min | Frontend/DevOps |
| Contenedores | CPU cAdvisor | < 70 % | 70–80 % por 5 min | > 80 % por 5 min | DevOps |
| Contenedores con nombre y límite de memoria configurado | cAdvisor `container_memory_working_set_bytes / container_spec_memory_limit_bytes` | ≤ 85 % | > 85 % por 5 min | — | DevOps |
| Host Windows | Windows exporter `100 × (1 − memoria disponible / memoria física)` | ≤ 90 % | > 90 % por 10 min | — | DevOps |
| Modelo de visión | p95 inferencia | ≤ 1 s | > 2 s por 5 min | > 5 s o fallas continuas | IA/Backend |
| Modelo de visión | Rechazos por umbral | Línea base estable | Aumento sostenido | > 100/10 min | IA |
| Google Drive | Operación de acceso/subida | Sin errores | Errores intermitentes | Fallos continuos | Backend |

Dashboard: los dashboards existentes se encuentran en `monitoreo/grafana/provisioning/dashboards/`. Las alertas técnicas están en `monitoreo/prometheus/rules/alerts.yml`.

La alerta de contenedor solo evalúa series con etiqueta `name` y límite mayor que cero; utiliza `working_set` para no contar la caché de páginas como memoria activa. La alerta de host cubre la presión global de memoria, incluidos los contenedores sin límite configurado, usando la memoria física disponible respecto del total informado por Windows exporter.

## Medición real de disponibilidad de la API (01/12/2026)

Prueba realizada entre las 20:51 y las 20:54, hora local, deteniendo el contenedor del backend. La alerta `APIcaida` usa `for: 1m`; los tiempos observados fueron:

| Tramo medido | Resultado |
|---|---|
| Detención del contenedor → `APIcaida` en firing | 96 s (60 s de `for: 1m`, 10 s de `group_wait` de Alertmanager y ciclo de evaluación) |
| `APIcaida` en firing → notificación recibida en el webhook | 7 s |
| Reinicio del contenedor → backend en estado `healthy` | 16 s |
| Arranque del contenedor → alerta resuelta y aviso `resolved` recibido | 44 s |

Evidencia: capturas del buzón de webhook.site con los avisos `firing` y `resolved` de `APIcaida`, y salida de PowerShell con los tiempos.
