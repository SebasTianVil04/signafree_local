# Flujo de aprobación de cambios

```mermaid
flowchart TD
    A[Solicitud RFC o incidencia] --> B[Clasificar: estándar, normal o emergencia]
    B --> C[Analizar alcance, dependencias y datos]
    C --> D[Evaluar riesgo y definir rollback]
    D --> E{¿Cambio estándar preaprobado?}
    E -- Sí --> F[Validaciones automáticas y registro]
    E -- No --> G{¿Emergencia crítica?}
    G -- Sí --> H[Aprobación rápida del responsable de guardia]
    G -- No --> I[Aprobación humana de producto y responsables técnicos]
    H --> J[Planificar ventana y comunicar]
    I --> J
    F --> K[Implementar en entorno local aislado]
    J --> K
    K --> L[CI: build, pruebas y healthchecks]
    L --> M{¿Criterios de aceptación completos?}
    M -- No --> N[Rollback y registrar incidencia]
    M -- Sí --> O[Validación funcional y aprobación de cierre]
    O --> P[Documentar evidencias y cerrar RFC]
```

## Explicación

1. **Solicitud:** registrar objetivo, responsable, alcance, servicios/datos afectados y ventana.
2. **Análisis y riesgo:** revisar frontend Angular, API FastAPI, PostgreSQL, Compose, datos, almacenamiento persistente y dependencias externas; incluir respaldo y reversión.
3. **Aprobación:** cambios normales requieren aprobación humana de producto y responsables afectados. Un cambio estándar solo se preaprueba si el procedimiento y el riesgo están acotados y el pipeline está verde. Una emergencia puede recibir aprobación rápida del responsable de guardia, pero conserva registro retrospectivo.
4. **Implementación y pruebas:** ejecutar CI en un Compose con nombre `ci-test-*`; no acceder al entorno que usa `docker-compose.yml`.
5. **Validación y cierre:** verificar pruebas y `/health`, comunicar resultado, guardar el respaldo/evidencia pertinente y cerrar el RFC.

La aprobación de una persona, el análisis de impacto, la decisión de restaurar datos y el cierre de un cambio normal no se automatizan: dependen de contexto, responsabilidad y potencial pérdida de datos.
