# RTO y RPO

Los valores son **PROPUESTOS – confirmar con el equipo**.

| Componente | RPO | RTO |
|---|---:|---:|
| PostgreSQL | 24 h (respaldo diario) | Medido en acta de restauración; objetivo inicial **PROPUESTO: 2 h** |
| API/backend | Último artefacto desplegado | **PROPUESTO: 30 min** |
| Frontend/Caddy | Código/versionado Git | **PROPUESTO: 30 min** |
| Redis | Sin persistencia configurada; caché recreable | **PROPUESTO: 15 min** |
| Modelos `.pth` | Último backup diario | **PROPUESTO: 2 h** |
| Videos/Drive | Última sincronización diaria | **PROPUESTO: 8 h** |

El RTO real de PostgreSQL se calcula con `restaurar_prueba.ps1` y se registra en `docs/continuidad/evidencia/acta-restauracion-*.md`.
