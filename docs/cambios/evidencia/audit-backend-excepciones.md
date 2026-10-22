# Excepciones de auditoria de dependencias — Backend

**Fecha:** 2026-10-22  
**Comando de linea base:** `pip-audit -r requirements.txt` (Python 3.11, venv aislado)  
**Resultado linea base (antes de remediacion):** `143 known vulnerabilities in 18 packages`  
**Snapshot:** `docs/cambios/evidencia/audit-backend-antes.txt`

## Resumen de excepciones

| Grupo | Avisos residuales | Decision | Justificacion |
|-------|-------------------|----------|---------------|
| `fastapi`/`starlette`/`anyio` | 10 PYSEC en `starlette` 0.27.0 | Excepcion + proyecto de migracion mayor | `fastapi 0.109.1` solo llega a `starlette 0.35.1`, insuficiente para los PYSEC que exigen `>=0.40` o `>=1.x`. Requiere migracion aparte (similar a Angular 19 -> 22). |
| `Pillow` (CVE-2026-112xxx) | 22 CVE | Excepcion + re-auditar al migrar CI | Requieren `Pillow 13.0.0`, que pide `Python>=3.11`. El CI usa `python:3.10-slim`. Con `Pillow 12.3.0` se cierran los 22 PYSEC-2026. |
| `pytest` | PYSEC-2026-1845 (x2) | Excepcion temporal | Fix solo en `pytest>=9.0.3`. Salto de dos mayores; probable ruptura con `pytest-asyncio 0.21.1`. Tanda futura. |
| `aiosmtplib` | PYSEC-2026-2338, PYSEC-2026-3805 | Excepcion temporal | Fix solo en `aiosmtplib>=5.1.2`. Salto de tres mayores; cambios de API de envio. Tanda futura. |
| `protobuf` | PYSEC-2026-1805 | Excepcion + re-auditar al subir mediapipe | `mediapipe 0.10.14` exige `protobuf<5`. El fix (`protobuf>=5.29.6`) requiere mediapipe mas nuevo. Se re-audita al actualizar mediapipe. |
| `ecdsa` | PYSEC-2026-1325 | Excepcion sin fix upstream | Minerva timing attack, sin parche disponible. Verificar que no se usa ECDSA. |

## Detalle por dependencia

### fastapi / starlette / anyio
- **Actual:** `fastapi 0.104.1`, `starlette 0.27.0`, `anyio 3.7.1`.
- **Avisos:** PYSEC-2026-161, PYSEC-2026-1941, PYSEC-2026-1943, PYSEC-2026-248, PYSEC-2026-249, PYSEC-2026-2280, PYSEC-2026-2281 y duplicados.
- **Decision:** no se toca en esta rama. Migracion mayor aparte (impacto en `pydantic`, `starlette`, `anyio`, dependencias cruzadas).

### Pillow 12.3.0
- **Actual:** `Pillow 12.3.0` (subido desde 10.4.0 en tanda 4).
- **Cerrado:** los 22 PYSEC-2026 (cubiertos en 12.3.0).
- **Residual:** los 22 CVE-2026-112xxx requieren `Pillow 13.0.0` -> `Python>=3.11`.
- **Mitigacion:** re-auditar cuando el CI migre a Python 3.11+.

### pytest 7.4.3
- **Fix:** `pytest>=9.0.3`.
- **Riesgo:** salto de 7 a 9; `pytest-asyncio 0.21.1` probablemente no compatible. Proyecto aparte.

### aiosmtplib 2.0.2
- **Fix:** `aiosmtplib>=5.1.2`.
- **Riesgo:** cambios de API (envio, TLS). Proyecto aparte.

### protobuf 4.25.9
- **Restriccion:** `mediapipe 0.10.14` requiere `protobuf<5`.
- **Fix:** `protobuf>=5.29.6`. Requiere `mediapipe` mas nuevo.
- **Mitigacion:** actualizar `mediapipe` en su propia tanda.

### ecdsa 0.19.2
- **Aviso:** PYSEC-2026-1325 (Minerva timing attack).
- **Sin fix upstream.**
- **Verificacion necesaria:** confirmar que no se usa ECDSA en el proyecto.
  - `Select-String -Path signafree_backend\app -Pattern "ecdsa|ES256|ES384|ES512" -Recurse`

## Verificacion en cada release

Desde `signafree_backend`:

```powershell
pip-audit -r requirements.txt
```

Comparar con `audit-backend-antes.txt` para confirmar que las vulnerabilidades residuales se corresponden exactamente con la tabla de excepciones.
