# Flujo de atención de alertas

```mermaid
flowchart LR
    A[Prometheus detecta] --> B[Alerta firing]
    B --> C[Alertmanager agrupa y notifica]
    C --> D{¿Impacto real?}
    D -->|Sí| E[Crear/actualizar ticket P1-P4]
    D -->|No| F[Descartar con motivo]
    E --> G[Triaje y asignación]
    G --> H[Acción de mitigación]
    H --> I[Verificar métricas y /ready]
    I --> J{¿Resuelto?}
    J -->|Sí| K[Cerrar ticket y alerta]
    J -->|No| L[Escalar]
    L --> G
    K --> M[Postmortem si fue crítico]
```

## Evidencia mínima

- Captura o exportación de la alerta en Grafana/Prometheus.
- Ticket interno o issue asociado.
- Hora de detección, respuesta y resolución.
- Comando o cambio aplicado.
- Estado final de `/ready`, targets Prometheus y dashboard.
