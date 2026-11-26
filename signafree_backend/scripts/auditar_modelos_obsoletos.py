import sys
import os
from pathlib import Path
from sqlalchemy import text

sys.path.append(str(Path(__file__).resolve().parent.parent))

from app.utilidades.base_datos import SessionLocal
from app.modelos.entrenamiento import ModeloIA
from app.servicios.extractor_secuencias import VERSION_SECUENCIAS

def auditar_modelos():
    db = SessionLocal()
    try:
        # NUEVO: Asumimos el rol de administrador para poder leer las tablas
        try:
            db.execute(text("SET ROLE rol_bd_admin"))
        except Exception as e:
            print(f"Advertencia: No se pudo cambiar al rol de BD: {e}")

        print(f"=== Auditoría de Modelos (Versión actual extractor: {VERSION_SECUENCIAS}) ===")
        modelos = db.query(ModeloIA).all()
        
        obsoletos = 0
        for m in modelos:
            if str(m.extractor_version) != str(VERSION_SECUENCIAS):
                obsoletos += 1
                print(f"- [OBSOLETO] {m.nombre}")
                print(f"  Versión modelo: {m.extractor_version}")
                print(f"  Fecha entrenamiento: {m.fecha_entrenamiento}")
                print(f"  Activo: {'Sí' if m.activo else 'No'}")
                print("-" * 50)
                
        print(f"Total de modelos obsoletos: {obsoletos}")
        if obsoletos > 0:
            print("ACCIÓN RECOMENDADA: Re-entrenar estos modelos o desactivarlos si están en producción.")
    finally:
        db.close()

if __name__ == "__main__":
    auditar_modelos()