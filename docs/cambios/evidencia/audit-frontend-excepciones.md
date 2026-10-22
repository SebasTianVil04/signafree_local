# Excepciones de auditoría de dependencias — Frontend v2

**Fecha:** 2026-10-21  
**Commit de referencia:** 0c0614c  
**Comando de línea base:** `npm audit --omit=dev`  
**Resultado línea base:** `12 vulnerabilities (5 moderate, 6 high, 1 critical)`  
**Verificación:** `npm audit --omit=dev | Select-String "vulnerabilities"` debe devolver exactamente la línea anterior.

## Resumen de excepciones

| Grupo | Severidad | Avisos | Decisión | Justificación |
|-------|-----------|--------|----------|---------------|
| Angular (`@angular/*`) | 9 avisos (moderate/high) | GHSA-48r7-hpm6-gfxm, GHSA-39pv-4j6c-2g6v, GHSA-jfgx-762w-99vr, GHSA-58w9-8g37-x9v5, GHSA-rgjc-h3x7-9mwg, GHSA-jj27-h5hq-8x99, GHSA-jhpw-976m-542j, GHSA-p297-fm68-3q8c, GHSA-hh8m-fm6v-7cvg | Excepción + migración mayor planificada | Sin parche en la serie 19.x (última 19.2.25). Migración a Angular 20/21 planificada fuera de este ciclo. |
| jsPDF | 1 critical (vía DOMPurify) | GHSA-vhxf-7vqr-mrjg y relacionados (DOMPurify XSS) | Excepción | No se usa `doc.html()`. Los PDFs se generan con datos estructurados; no hay entrada HTML de usuario. El vector del aviso no se ejerce. |
| xlsx | 2 avisos (high) | GHSA-4r6h-8v6p-xvw6 (prototype pollution), GHSA-5pgg-2g8v-p4x9 (ReDoS) | Excepción | Solo se usa para escritura (`XLSX.writeFile`). No se leen archivos subidos por el usuario. Los avisos requieren parsear entradas maliciosas. |
| brace-expansion / minimatch | 2 high | GHSA-3ppc-4f35-3m26, GHSA-7r86-cg39-jmmj, GHSA-23c5-xmqv-rm74, GHSA-vfj7-8cjw-p6xm | Excepcion | Dependencias de tooling de build (glob, webpack-dev-server, karma). No se envian al bundle de produccion. 'npm audit fix' no las resuelve sin --force; migracion de tooling evaluada fuera de este ciclo. |

## Detalle por dependencia

### Angular
- **Versión actual:** 19.2.25 (sin parche en la rama 19).
- **Avisos:** los 9 GHSA listados arriba.
- **Decisión:** excepción documentada. No se aplica `npm audit fix --force` porque instalaría Angular 20/21 con cambios breaking no planificados.
- **Plan:** migración mayor evaluada en el roadmap técnico. Mientras tanto, se mantiene la versión 19.2.25 con seguimiento de parches.

### jsPDF
- **Versión actual:** `^2.4.0` (resuelta a 2.5.2).
- **Aviso crítico:** DOMPurify XSS a través de `jspdf.html()`. `npm audit fix --force` instalaría `jspdf@4.2.1` (breaking).
- **Uso real:** `new jsPDF(...)` + `autoTable` con datos de la aplicación. **No se llama a `doc.html()`** en ningún componente.
- **Decisión:** excepción. El vector no se ejerce. Se revisará si en el futuro se incorpora `doc.html()` o sanitización de HTML de usuario.

### xlsx
- **Versión actual:** `^0.17.5` (resuelta a 0.18.5, sin parche en npm).
- **Avisos:** prototype pollution y ReDoS.
- **Uso real:** únicamente `XLSX.utils.json_to_sheet`, `book_new`, `book_append_sheet` y `writeFile`. **No se lee ningún archivo** (`readFile` no aparece).
- **Decisión:** excepción. El vector requiere parsear un archivo malicioso; aquí solo se generan archivos a partir de datos controlados.

## Verificación en cada release

Ejecutar desde `signaFree-frontend-v2`:

```powershell
npm audit --omit=dev | Select-String "vulnerabilities"
