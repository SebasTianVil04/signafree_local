# Registro y KPIs de incidentes

Endpoint administrativo: `GET /api/v1/admin/tickets/kpis?desde=...&hasta=...`.

## KPIs

- MTTA: minutos desde creación hasta primera respuesta.
- MTTR: minutos desde creación hasta resolución.
- SLA: porcentaje de tickets que cumplieron respuesta y resolución dentro de su objetivo.
- Conteos por P1–P4, estado y categoría.

Los resultados pueden estar incompletos para tickets antiguos sin fechas nuevas. El panel administrativo muestra tarjetas simples de Total, MTTA, MTTR y SLA.
