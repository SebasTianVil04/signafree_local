# RTO y RPO

Los objetivos son **PROPUESTOS – confirmar con el equipo**. Las mediciones son reales y se indican con su fecha.

## Objetivos

| Componente | RPO | RTO | Estado |
|---|---|---|---|
| PostgreSQL | 24 h (respaldo diario) | **PROPUESTO: 2 h** | Restauracion de datos medida: ~4 s (ver mediciones y actas). El RTO de desastre es mayor |
| API/backend | Último artefacto desplegado | **PROPUESTO: 30 min** | Medido: ver tabla de mediciones |
| Frontend/Caddy | Código versionado en Git | **PROPUESTO: 30 min** | Pendiente de medir |
| Redis | Sin persistencia; caché recreable | **PROPUESTO: 15 min** | No requiere restauración de datos |
| Modelos `.pth` | Último respaldo diario | **PROPUESTO: 2 h** | Depende de que el respaldo de volúmenes esté activo |
| Videos/Drive | Última sincronización diaria | **PROPUESTO: 8 h** | Pendiente de confirmar |

## Mediciones reales (30/11/2026)

| Escenario | Tiempo medido |
|---|---|
| Reinicio del backend con imagen ya construida, hasta estado healthy | 29 s |
| Precalentamiento de los 6 modelos de reconocimiento tras el arranque | aprox. 120 s |
| Reconstrucción de la imagen del backend (peor caso, sin imagen disponible) | 283 s |
| Restauración de PostgreSQL desde respaldo local (30/11/2026) | 4.24 s en total, pg_restore 2.33 s |
| Restauración de PostgreSQL desde la copia sincronizada en OneDrive (30/11/2026) | 3.75 s en total, pg_restore 1.98 s |

## Medición real de detección y recuperación de la API (01/12/2026)

Prueba realizada entre las 20:51 y las 20:54, hora local, al detener y reiniciar el contenedor del backend:

| Tramo medido | Tiempo |
|---|---|
| Detención del contenedor → `APIcaida` en firing | 96 s (60 s de `for: 1m`, 10 s de `group_wait` de Alertmanager y ciclo de evaluación) |
| `APIcaida` en firing → notificación recibida en el webhook | 7 s |
| Reinicio del contenedor → backend en estado `healthy` | 16 s |
| Arranque del contenedor → alerta resuelta y aviso `resolved` recibido | 44 s |

Los 16 s miden la recuperación del estado `healthy` desde el reinicio; los 44 s corresponden al tiempo desde el arranque hasta la resolución y recepción del aviso, no a una medición adicional del tiempo de interrupción total. Evidencia: capturas del buzón de webhook.site con los mensajes `firing` y `resolved` de `APIcaida`, y salida de PowerShell con los tiempos.


La base actual pesa 1.43 MB, por lo que la restauración de datos tarda segundos. El RTO de un desastre real es mayor, porque incluye diagnóstico, recrear el contenedor, cargar los roles con el archivo `.globals.sql`, restaurar el dump y verificar la aplicación. Las pruebas se hicieron sobre una base temporal del mismo servidor, donde los roles ya existen; la restauración completa en otra máquina queda pendiente de prueba.

Lectura: si la imagen existe, el servicio responde en menos de 1 minuto, aunque las primeras predicciones pueden ser más lentas durante el precalentamiento. Si hay que reconstruir la imagen, el backend vuelve en unos 5 a 6 minutos. El objetivo de 30 min deja margen para diagnóstico y recuperación manual.

## Condiciones del RPO

- El RPO de 24 h solo se cumple mientras la tarea programada de respaldo diario esté registrada y ejecutándose. El respaldo previo a la migración (`pf-antes.dump`, 1.43 MB) se hizo manualmente.
- Los datos creados después del último respaldo se pierden. Para reducir el RPO por debajo de 24 h se requeriría archivado WAL o respaldos más frecuentes.

La restauracion de PostgreSQL se midio con `restaurar_prueba.ps1` y queda registrada en `docs/continuidad/evidencia/acta-restauracion-*.md`.
