# Plan de reversión local

## Alcance seguro

Este plan opera exclusivamente sobre el proyecto Compose `ci-test-localdeploy`, con volúmenes propios y puertos 18080/18001. No usa ni sustituye el `docker-compose.yml` actual, su puerto 8080 ni su volumen PostgreSQL. El rollback automático solo cambia las imágenes backend/frontend; no restaura la base automáticamente.

## Antes de desplegar

1. Ejecutar `.\automatizacion\deploy-local.ps1`.
2. El script levanta únicamente `db`, espera PostgreSQL y genera `pg_dump --format=custom` antes de construir o arrancar las nuevas imágenes.
3. Verificar que el archivo `automatizacion\backups\release-*.dump` existe y tiene tamaño mayor que cero.
4. El script construye imágenes con etiquetas únicas y guarda etiqueta actual/anterior en `automatizacion\state\deployment.json`.

## Rollback automático

Si build o healthcheck falla y hay una versión anterior registrada, el script inicia backend y frontend con la etiqueta anterior y comprueba otra vez la API y la web. En el primer despliegue, sin etiqueta anterior, detiene solo backend y web del proyecto aislado; conserva PostgreSQL, backup e imágenes para diagnóstico.

Comprobaciones de salud:

- `http://127.0.0.1:18001/health`: HTTP 200 y JSON con `"estado":"saludable"`.
- `http://127.0.0.1:18080/`: HTTP 200.

## Rollback manual de aplicación

```powershell
.\automatizacion\rollback-manual.ps1
```

Por defecto usa `previousTag` del estado. Para seleccionar otra imagen existente:

```powershell
.\automatizacion\rollback-manual.ps1 -ReleaseTag release-AAAAMMDDhhmmss-xxxxxx
```

El script valida salud, cambia el estado de versiones y conserva el backup. No restaura los datos.

## Recuperar datos sin sobreescribir la base activa

Revisar primero el backup y restaurarlo en una base nueva de revisión del contenedor aislado. Ejemplo de flujo, sustituyendo el nombre del backup por uno verificado:

```powershell
docker compose --project-name ci-test-localdeploy --file automatizacion\docker-compose.local.yml exec -T db createdb -U postgres signafree_restore_review
docker compose --project-name ci-test-localdeploy --file automatizacion\docker-compose.local.yml cp automatizacion\backups\release-AAAAMMDDhhmmss-xxxxxx.dump db:/tmp/review.dump
docker compose --project-name ci-test-localdeploy --file automatizacion\docker-compose.local.yml exec -T db pg_restore -U postgres -d signafree_restore_review /tmp/review.dump
```

La copia al contenedor puede hacerse también con `docker compose cp` desde la raíz del proyecto; confirmar la ruta aceptada por la versión local de Compose. Validar la BD restaurada antes de solicitar cualquier reemplazo de la activa. Restaurar sobre la base usada por la aplicación requiere RFC/aprobación del responsable de datos y procedimiento separado.

## Evidencia de cierre

Guardar versión anterior y nueva, healthchecks, hora UTC, ubicación del backup, salida de pruebas, causa del rollback y aprobación de cierre. No usar `down -v`, prune ni borrado de volúmenes como parte de la reversión.
