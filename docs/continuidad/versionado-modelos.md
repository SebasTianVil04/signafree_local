# Versionado y respaldo de modelos

La aplicación usa `gestor_versiones.py` y la tabla `versiones_modelo` para registrar versiones y modelos activos.

- No activar un modelo con regresión: el umbral actual es configurable con `ROLLBACK_UMBRAL_REGRESION`.
- Mantener al menos 3 versiones `.pth` conocidas.
- Cada activación conserva nombre, accuracy global, accuracy por clase y estado activa.
- Copiar el archivo `.pth` activo y las versiones aprobadas al volumen `modelos_entrenados`.
- Retener una versión local anterior y una copia en el respaldo fuera del equipo.
- Restaurar primero el `.pth` y validar su carga antes de activar.
- Datasets y videos relacionados deben conservarse con el mismo identificador de versión.
