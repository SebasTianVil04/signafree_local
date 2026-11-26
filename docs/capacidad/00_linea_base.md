# Línea base de capacidad – SignaFree

Fecha: ____  Responsable: ____  Entorno: local (Docker Desktop / WSL2)

## 1. Host
| Recurso | Valor |
|---|---|
| CPU (núcleos lógicos) | |
| RAM total (GB) | |
| Disco libre (GB) | |
| Versión de Docker / Compose | |

## 2. Servicios y consumo en reposo
| Servicio | Estado | CPU % | Memoria (uso / %) | Red (E/S) | Límites definidos (sí/no) |
|---|---|---|---|---|---|
| db | | | | | |
| backend | | | | | |
| web (Caddy) | | | | | |
| tunnel | | | | | |

## 3. Consumo bajo uso (cámara 30 s / navegación)
| Servicio | CPU % pico | Memoria pico | Observación |
|---|---|---|---|
| backend | | | |
| db | | | |

## 4. Datos y volúmenes
| Volumen | Tamaño |
|---|---|
| PostgreSQL | |
| archivos_subidos / uploads | |
| Tamaño de la BD | |

## 5. PostgreSQL
| Indicador | Valor |
|---|---|
| Conexiones actuales | |
| max_connections | |
| % uso | |

## 6. Concurrencia real
| Indicador | Valor real | Valor del modelo |
|---|---|---|
| Peticiones/min en el pico (24 h) | | 1 980 |
| Solicitudes/s en el pico | | 33 |
| Usuarios diarios | | 500 |
| Sesiones concurrentes estimadas | | 250 (con 5 000 usuarios) |

## 7. Decisiones
- Reconocimiento corre en: servidor / navegador / híbrido
- API stateless: sí / no (hallazgos: ____)
- Cuello de botella probable: ____