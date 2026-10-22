# Matriz de riesgos

Escala cualitativa: probabilidad e impacto bajo/medio/alto. El responsable es el rol que debe controlar el riesgo antes de aprobar.

| Riesgo | Probabilidad | Impacto | Mitigación | Responsable |
|---|---|---|---|---|
| Ejecutar por error el Compose productivo/local existente | Baja | Alto | Scripts fijan el archivo Compose nuevo, exigen prefijo `ci-test-`, no usan `docker compose down` y publican solo 18080/18001 | DevOps |
| Contaminar o sobrescribir datos del proyecto | Baja | Crítico | Volumen PostgreSQL con nombre de proyecto nuevo; respaldo aislado; no se monta `.env`, volúmenes ni backup de datos existente | Responsable BD |
| Fallo de instalación de dependencias Python | Media | Alto | Python 3.10 en Dockerfile CI; build reproducible desde requirements; conservar logs y fijar versiones al resolver incompatibilidades | Backend |
| Diferencias entre el dump de esquema y permisos vigentes | Alta | Alto | No reutilizar el dump antiguo; generar esquema desde SQLAlchemy en la BD aislada y aplicar permisos después de crear modelos | Responsable BD |
| Pruebas sensibles a filas previas | Media | Alto | Base recién creada, seeds de arranque de la aplicación y tests sin apuntar al entorno local | Backend |
| Falta de lint/estilo automatizado | Alta | Medio | No presentar build como lint; agregar Angular ESLint/Ruff en una RFC separada | Frontend y backend |
| Fallo en tests del navegador por Chrome/Karma | Media | Medio | Imagen Playwright versionada; ejecutar Karma headless y Playwright; conservar logs/artifacts y no omitir fallos | Frontend |
| Etiquetas de imagen perdidas o estado local inválido | Baja | Alto | Etiqueta única por despliegue y estado JSON local; abortar si el estado no se puede leer | DevOps |
| Esquema cambiado y versión anterior incompatible | Media | Alto | No ejecutar restauración de BD automática; respaldo previo y aprobación del responsable de datos | Responsable BD |
| Actualización de paquete vulnerable o incompatible | Media | Alto | Revisión de lockfiles y audit de dependencias como acción pendiente; aprobar excepciones documentadas | Mantenedores |
| Pipeline GitHub Actions no aplicable a la raíz | Alta | Medio | La raíz actualmente no tiene `.git`; alojar el workflow en el repositorio que contenga ambos componentes antes de habilitarlo | Propietario del repositorio |
| Credenciales CI reutilizadas fuera de pruebas | Baja | Crítico | Valores identificados para CI, no reutilizar en servicios reales; nunca importar `.env` local | DevOps |
| Volúmenes o imágenes de pruebas acumulados | Media | Bajo | Proyectos CI con nombre único, sin `down -v` ni prune; revisar y retirar solo recursos confirmados manualmente | Operador local |
