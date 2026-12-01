# Cronograma de respaldos

Frecuencia propuesta: diaria a las 02:00, ajustable con `instalar-tarea-respaldo.ps1`.

| Actividad | Frecuencia | Evidencia |
|---|---|---|
| Dump PostgreSQL custom | Diario | Archivo `.dump` + `.sha256` |
| Verificación `pg_restore --list` | Con cada dump | Log de ejecución |
| Copia externa | Diario | Directorio configurado |
| Copia fuera del equipo | Diario | Carpeta Drive/rclone |
| Restauración temporal | Mensual/PROPUESTO | Acta en `docs/continuidad/evidencia/` |
| Revisión de retención | Mensual | Archivos dentro del periodo |
| Prueba de pérdida de equipo | Semestral/PROPUESTO | Acta y checklist |

Registrar la tarea con:

```powershell
.\scripts\backup\instalar-tarea-respaldo.ps1 -Hora "02:00" -ExternalBackupDir "E:\SignaFree" -OffsiteBackupDir "C:\Ruta\Drive\SignaFree"
```

Verificar:

```powershell
schtasks /Query /TN SignaFree-Respaldo-Diario /V /FO LIST
Get-ScheduledTask -TaskName SignaFree-Respaldo-Diario
Get-ScheduledTaskInfo -TaskName SignaFree-Respaldo-Diario
```
