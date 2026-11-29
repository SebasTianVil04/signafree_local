# Matriz de riesgos y activos críticos

Reutiliza riesgos de [docs/cambios/matriz-riesgos.md](/C:/Users/LENOVO/Desktop/signafree-local/docs/cambios/matriz-riesgos.md).

| Activo/riesgo | Probabilidad propuesta | Impacto | Control | Responsable |
|---|---|---|---|---|
| PostgreSQL perdido/corrupto | Media | Crítico | pg_dump diario, restore temporal, 3-2-1 | Responsable BD |
| Disco del equipo falla | Media | Crítico | Copia externa y copia fuera del equipo | DevOps |
| Volumen Redis perdido | Baja | Medio | Redis no contiene datos permanentes críticos | Backend |
| Modelos `.pth` borrados | Media | Alto | Backup de volumen y versionado en BD | IA |
| Videos/dataset borrados | Media | Alto | Volumen `archivos`, Drive sincronizado y restore | Contenido/IA |
| Migración incompatible | Media | Alto | Alembic y rollback de aplicación | Backend/BD |
| Credenciales expuestas | Media | Crítico | Variables obligatorias y rotación | DevOps |
| Caddy/frontend fuera de servicio | Media | Alto | Reconstrucción y rollback de imagen | Frontend/DevOps |
