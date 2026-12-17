# SLA de incidentes

Los valores son **PROPUESTOS – confirmar con el equipo**.

| Prioridad | Primera respuesta | Resolución objetivo | Escalamiento |
|---|---:|---:|---|
| P1 | 15 min | 4 h | Inmediato a DevOps, BD/backend/IA y producto |
| P2 | 30 min | 8 h | Responsable técnico en 30 min |
| P3 | 2 h | 24 h | Responsable del servicio |
| P4 | 8 h | 48 h | Cola programada |

MTTA = creación hasta `fecha_primera_respuesta`. MTTR = creación hasta `fecha_resolucion`. La API calcula `% de cumplimiento SLA` con las marcas disponibles y conserva tickets antiguos con campos nulos.
