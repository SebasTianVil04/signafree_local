# Cambios sugeridos a archivos existentes (no aplicados)

No se modificó ningún archivo existente. Los siguientes son cambios opcionales para que el equipo los aplique después de aprobarlos.

## Frontend: scripts de calidad

Archivo: `signaFree-frontend-v2/package.json`, objeto `"scripts"` (líneas 4–10 según el archivo inspeccionado). No añadir `ng lint` todavía: `angular.json` no tiene target `lint` y no hay Angular ESLint instalado. Primero ejecutar y revisar `ng add @angular-eslint/schematics` en una rama de trabajo; esa herramienta modifica manifiestos y genera configuración. Después, agregar dentro del objeto scripts esta línea exacta:

```json
"lint": "ng lint"
```

Tras instalar y configurar Prettier como dependencia aprobada, añadir:

```json
"format:check": "prettier --check \"src/**/*.{ts,html,scss,json}\""
```

La configuración ESLint/Prettier y sus dependencias deben estar comprometidas con sus lockfiles en el repositorio frontend; no se recomienda agregar comandos antes de crear esos archivos.

## Frontend: corregir unit tests fallidos observados

La ejecución aislada aprobó 210 pruebas backend y detectó un fallo de compilación Angular previo a ejecutar todas las pruebas frontend. En `signaFree-frontend-v2/src/app/servicios/clase.service.spec.ts`, cambiar la importación de línea 3 de:

```typescript
import { ClaseService } from './clase.service';
```

a:

```typescript
import { ClasesService } from './clase.service';
```

Actualizar en ese mismo spec todas las referencias `ClaseService` a `ClasesService`, incluida la inyección, porque el símbolo exportado por `clase.service.ts` es `ClasesService`.

Karma también informa que no puede resolver `jquery/dist/jquery.min.js` desde el objeto `scripts` de `angular.json` por el campo `exports` de jQuery 4.0.0. Revisar el último elemento jQuery del array de `projects.signaFree-frontend-v2.architect.test.options.scripts` (actualmente `jquery/dist/jquery.min.js`) y usar una ruta compatible con el paquete instalado o fijar una versión compatible de jQuery y regenerar el lockfile. No quitar la dependencia sin verificar las pruebas que usan el global `$`.

## Backend: linter y auditoría

Archivo: `signafree_backend/requirements.txt`, junto a las dependencias de pruebas. Agregar versiones acordadas por el equipo para Ruff y la herramienta de auditoría (por ejemplo pip-audit), luego configurar `ruff check app test` y `pip-audit -r requirements.txt` en el pipeline. No se incluye una versión arbitraria porque el manifiesto actual no fija estas herramientas y su selección requiere revisión de compatibilidad.

## Estructura Git y workflow

La carpeta de trabajo no es un repositorio Git y frontend/backend son repositorios distintos. Para activar `.github/workflows/ci-validation.yml` como validación de ambos, crear o elegir un repositorio raíz que incluya ambos subdirectorios y estos archivos nuevos; alternativamente, adaptar el workflow al repositorio que realmente contenga ambos componentes. No copiarlo al workflow frontend existente hasta confirmar que su checkout incluye backend y carpeta `automatizacion/`.

## Convención de cambios

En ambos repositorios, acordar si se adopta Conventional Commits o etiquetas/versiones fechadas. Después, ajustar las plantillas nuevas y configurar reglas de rama/PR en el repositorio anfitrión. Ninguna regla de protección se activa desde este workspace.

## Puertos y Compose

No añadir servicios ni cambiar scripts del `docker-compose.yml` existente. Para operar el stack de validación/despliegue aislado, invocar los scripts PowerShell nuevos. Cambiar cualquier servicio, volumen, variable o puerto del Compose actual requiere un RFC separado.
