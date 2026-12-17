# Plan de recuperación ante desastres (DRP)

Los responsables y objetivos son **PROPUESTOS – confirmar con el equipo**.

## Activos críticos

| Activo | Evidencia en Compose | Impacto |
|---|---|---|
| PostgreSQL | Volumen `pgdata`, servicio `db` | Datos y usuarios |
| Redis | Servicio `redis`; no hay volumen persistente configurado | Caché/sesiones auxiliares |
| Archivos subidos | Volumen `archivos` | Imágenes, videos y dataset |
| Modelos entrenados | Volumen `modelos_entrenados` | Inferencia e historial |
| Modelo IA | Volumen `modelo_ia` | Reconocimiento en ejecución |
| Catálogos | Carpeta montada `./catalogos` | Contenido educativo |
| Frontend/Caddy | Imagen construida y `Caddyfile.local` | Interfaz |

## Escenarios

- Contenedor caído: reiniciar y verificar `/ready`, PostgreSQL y Redis.
- Volumen PostgreSQL corrupto: detener el backend, restaurar dump en base temporal y sustituir solo con aprobación.
- Borrado accidental: restaurar punto diario más cercano en base temporal y validar conteos.
- Falla de disco/equipo: reconstruir Docker en equipo alterno, restaurar dumps de copia 3 y volúmenes críticos.
- Migración fallida: usar [plan de reversión](/C:/Users/LENOVO/Desktop/signafree-local/docs/cambios/plan-reversion.md).
- Pérdida de equipo: obtener dump/copia externa, reconstruir imágenes y restaurar PostgreSQL primero.

## Activación

1. Declarar incidente P1/P2.
2. Registrar hora, responsable y alcance.
3. Contener cambios escritos.
4. Recuperar PostgreSQL, Redis, archivos y modelos.
5. Validar `/health`, `/ready` y rutas críticas.
6. Confirmar integridad de datos.
7. Cerrar con postmortem si hubo pérdida o indisponibilidad.
