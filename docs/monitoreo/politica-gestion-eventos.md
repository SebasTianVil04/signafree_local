# Política de gestión de eventos

Herramienta: Prometheus para detección, Grafana para visualización y Alertmanager para notificación.

| Nivel | Definición | Ejemplos reales del proyecto | Actúa | Atención propuesta |
|---|---|---|---|---|
| Info | Cambio o ejecución normal, sin impacto | `/health=200`, despliegue iniciado, respaldo creado, modelo activado | Operador/registro | Revisar en el siguiente turno |
| Warning | Riesgo o degradación sin caída total | Latencia p95 alta, CPU/memoria alta, rechazos del modelo, 1–2 % 5xx | Dueño del servicio | **15 min – PROPUESTO – confirmar** |
| Error | Impacto, caída o pérdida de servicio | API down, PostgreSQL down, `/ready=503`, frontend no responde | DevOps + dueño técnico | **5 min – PROPUESTO – confirmar** |

Servicios: API, PostgreSQL, Redis, frontend/Caddy, modelo de visión y Google Drive.

## Gestión

1. La regla o comprobación genera el evento y conserva etiquetas de servicio/severidad.
2. Alertmanager agrupa y notifica; el receptor no debe incluir datos personales ni cadenas de conexión.
3. El triaje verifica si existe un incidente y abre ticket P1–P4 cuando aplica.
4. El responsable registra hora de detección, primera respuesta, mitigación y cierre.
5. Warning repetido o correlacionado se eleva a Error.
6. Error resuelto genera postmortem si afectó disponibilidad o integridad.
