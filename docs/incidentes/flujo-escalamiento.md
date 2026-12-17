# Flujo de escalamiento

```mermaid
flowchart TD
    A[Alerta o ticket] --> B[Triaje]
    B --> C[Impacto y urgencia]
    C --> D[P1]
    C --> E[P2]
    C --> F[P3/P4]
    D --> G[DevOps + Backend/BD + Producto]
    E --> H[Responsable del servicio + DevOps]
    F --> I[Cola operativa]
    G --> J[Escalamiento ejecutivo si se incumple SLA]
    H --> J
    I --> K[Seguimiento normal]
    J --> L[Contención y recuperación]
    K --> L
    L --> M[Resolución y confirmación]
```

Responsables propuestos: DevOps, backend, base de datos, frontend, IA y producto. Confirmar nombres y guardias.
