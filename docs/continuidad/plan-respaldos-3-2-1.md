# Plan de respaldos 3-2-1

Implementación: `scripts/backup/respaldo-3-2-1.ps1`.

| Copia | Medio | Frecuencia propuesta | Responsable |
|---|---|---|---|
| 1 | Volumen PostgreSQL `pgdata` | Permanente por Docker | Responsable BD |
| 2 | Dump local o unidad externa | Diario | DevOps |
| 3 | Carpeta fuera del equipo (Drive/rclone sincronizada) | Diario | Propietario del servicio |

- El respaldo local se crea como `pg_dump -Fc` dentro del contenedor `db`.
- Se calcula SHA-256 y se verifica con `pg_restore --list`.
- Retención configurable por `SIGNAFREE_BACKUP_RETENTION_DAYS`.
- Copia 2: `SIGNAFREE_EXTERNAL_BACKUP_DIR`.
- Copia 3/fuera del sitio: `SIGNAFREE_OFFSITE_BACKUP_DIR`.
- Redis no tiene volumen persistente; no se considera dato crítico.
- Modelos y archivos requieren copias adicionales porque no están incluidos automáticamente en `pg_dump`.

## Limitaciones actuales

- Las unidades C: y D: del equipo son particiones de un mismo disco fisico (SSD). La copia en D: protege contra borrado accidental o corrupcion de archivos, pero no contra la falla del disco.
- La copia fuera del equipo usa la cuenta institucional de OneDrive. Los administradores de esa cuenta pueden acceder a los archivos y la copia depende de que la cuenta siga activa.
- Mejora planificada: conectar un medio fisico externo (pendrive o disco USB) y definir SIGNAFREE_EXTERNAL_BACKUP_DIR con su letra de unidad; cifrar con contrasena los respaldos antes de subirlos.
- Los respaldos contienen datos de usuarios y hashes de contrasenas: la carpeta de la nube debe permanecer privada.
