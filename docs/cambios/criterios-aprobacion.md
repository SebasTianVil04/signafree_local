# Criterios de aprobación del despliegue local

La aprobación es de la versión y el entorno `ci-test-localdeploy`; no constituye autorización para modificar el Compose o la base actual.

| Comprobación | Criterio medible | Evidencia |
|---|---|---|
| Alcance | Project name empieza por `ci-test-`; se usa el Compose nuevo | Salida de Compose y script |
| Puertos | Web responde por 18080 y API por 18001; no se publican 8080 ni 5432 | `docker compose config` y requests HTTP |
| PostgreSQL | Servicio healthy antes de la copia previa y de arrancar la API | Healthcheck `pg_isready` |
| Backup | Dump custom previo a build/deploy, existe y mide más de 0 bytes | Archivo en `automatizacion/backups/` y fecha UTC |
| Construcción | Backend y frontend se construyen con etiqueta de release nueva | Resultado `docker compose build` |
| API | `GET /health` retorna HTTP 200 con `estado=saludable` en máximo 90 s | Respuesta/healthcheck |
| Web | `GET /` retorna HTTP 200 en máximo 90 s | Respuesta HTTP |
| Backend | `compileall`, `pip check` y todos los tests pytest terminan con código 0 | Logs y total pytest |
| Frontend | Build, Karma/Jasmine headless y Playwright terminan con código 0 | Reporte del runner |
| Seguridad de datos | No se montan `.env`, `pgdata`, backups de usuario ni directorios de datos existentes | Inspección del Compose |
| Reversión | Etiqueta anterior guardada o rollback de primera instalación detiene solo backend/web aislados | `deployment.json` y logs |
| Aprobación | Aprobador humano requerido para cambio normal; evidencia registrada | RFC/Pull Request |

Un solo criterio fallido bloquea la aprobación. No se permite convertir una falla de test o healthcheck en éxito mediante reintentos ilimitados o exclusión silenciosa.
