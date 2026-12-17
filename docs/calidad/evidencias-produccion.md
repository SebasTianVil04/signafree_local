# Evidencias reales para la entrega

La ejecución de los comandos puede requerir variables y servicios definidos manualmente. Las casillas deben marcarse solo con evidencia obtenida.

## Comandos exactos

```powershell
# Despliegue y salud
docker compose ps
Invoke-WebRequest http://127.0.0.1:8080/ -UseBasicParsing
Invoke-WebRequest http://127.0.0.1:8001/health -UseBasicParsing
Invoke-WebRequest http://127.0.0.1:8001/ready -UseBasicParsing

# Monitoreo
docker compose --file monitoreo/docker-compose.monitoring.yml ps
Start-Process http://127.0.0.1:19090/targets
Start-Process http://127.0.0.1:13000

# CI
git status
git log --oneline -10
docker compose --file automatizacion/docker-compose.ci.yml config --quiet

# Backups y restauración
.\scripts\backup\respaldo-3-2-1.ps1 -DryRun
.\scripts\backup\respaldo-3-2-1.ps1
.\restaurar_prueba.ps1

# Reversión
.\automatizacion\rollback-manual.ps1
```

## Checklist

- [ ] Captura de `docker compose ps` con PostgreSQL, Redis, backend y web.
- [ ] Captura HTTP 200 de `/health`.
- [ ] Captura `/ready` con PostgreSQL y Redis disponibles.
- [ ] Captura de targets Prometheus `UP`.
- [ ] Captura de dashboard Grafana.
- [ ] Captura de alerta firing y resolved.
- [ ] Captura de correo/webhook recibido.
- [ ] Exportación de alert rules validadas.
- [ ] Captura de ticket P1/P2/P3/P4.
- [ ] Exportación de MTTA, MTTR y SLA.
- [ ] Captura de pantalla HTTPS/Cloudflare.
- [ ] Evidencia de CI verde.
- [ ] Captura de pruebas seguridad/pytest/Karma/Playwright.
- [ ] Hash SHA-256 y resultado `pg_restore --list`.
- [ ] Acta de restauración temporal.
- [ ] Duración real y comparación con RTO **PROPUESTO**.
- [ ] Captura de rollback y `/health` posterior.
- [ ] Captura de respaldo local/externo/fuera del equipo.
- [ ] Captura de tarea programada y última ejecución.
