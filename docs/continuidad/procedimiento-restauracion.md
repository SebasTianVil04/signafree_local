# Procedimiento de restauración

1. Registrar el incidente y elegir el punto de respaldo.
2. Obtener el archivo `.dump` y confirmar su SHA-256.
3. Ejecutar una restauración temporal, nunca primero sobre la base activa.
4. Verificar tablas, usuarios y datos críticos.
5. Ejecutar `restaurar_prueba.ps1` y conservar el acta generada.
6. Solicitar aprobación del responsable de datos antes de sustituir la base activa.
7. Detener el backend si se reemplaza la base.
8. Restaurar con `pg_restore --clean --if-exists` en una base aprobada.
9. Ejecutar migraciones solo si corresponde y validar `/ready`.
10. Activar la aplicación y verificar rutas críticas.

Comandos orientativos:

```powershell
.\scripts\backup\respaldo-3-2-1.ps1 -DryRun
.\restaurar_prueba.ps1
docker compose ps
```
