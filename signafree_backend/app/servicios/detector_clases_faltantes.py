import json
from sqlalchemy.orm import Session
from app.modelos.dataset import VideoDataset, CategoriaDataset, EstadoVideo
from app.modelos.categoria import Categoria
from app.modelos.entrenamiento import ModeloIA


def _normalizar(lista):
    return {str(s).upper() for s in (lista or []) if s}


def _parsear_mapa(modelo):
    if not modelo or not modelo.clases_por_categoria:
        return None
    try:
        valor = modelo.clases_por_categoria
        return valor if isinstance(valor, dict) else json.loads(valor)
    except Exception:
        return None


def _parsear_clases_json(modelo):
    if not modelo or not modelo.clases_json:
        return []
    try:
        valor = modelo.clases_json
        lista = valor if isinstance(valor, list) else json.loads(valor)
        return [str(s) for s in lista if s]
    except Exception:
        return []


def _obtener_modelo_para_categoria(db: Session, categoria_dataset_id: int):
    cat_ds = db.query(CategoriaDataset).filter(CategoriaDataset.id == categoria_dataset_id).first()

    if cat_ds and cat_ds.categoria_id:
        cat = db.query(Categoria).filter(Categoria.id == cat_ds.categoria_id).first()
        if cat and cat.modelo_ia_id:
            modelo = db.query(ModeloIA).filter(ModeloIA.id == cat.modelo_ia_id).first()
            if modelo:
                return modelo, cat_ds, "modelo_ia_id"

    modelos = db.query(ModeloIA).filter(ModeloIA.clases_por_categoria.isnot(None)).all()
    for modelo in modelos:
        mapa = _parsear_mapa(modelo)
        if mapa and str(categoria_dataset_id) in mapa:
            return modelo, cat_ds, "mapa_por_clave"

    return None, cat_ds, "sin_modelo"


def detectar_clases_faltantes(db: Session, categoria_dataset_id: int) -> dict:
    clases_dataset = [r[0] for r in db.query(VideoDataset.sena).filter(
        VideoDataset.categoria_id == categoria_dataset_id,
        VideoDataset.estado == EstadoVideo.APROBADO
    ).distinct().all() if r[0]]

    modelo, cat_ds, origen_lookup = _obtener_modelo_para_categoria(db, categoria_dataset_id)
    mapa = _parsear_mapa(modelo)
    clases_dataset_norm = _normalizar(clases_dataset)

    if mapa is None:
        clases_modelo_relevantes = _normalizar(_parsear_clases_json(modelo))
        faltantes = sorted(clases_dataset_norm - clases_modelo_relevantes)
        contaminadas = []
        fuente = "clases_json_global"
    else:
        clases_modelo_relevantes = _normalizar(mapa.get(str(categoria_dataset_id), []))
        faltantes = sorted(clases_dataset_norm - clases_modelo_relevantes)
        contaminadas = []
        for otro_cat_id_str, otras_clases in mapa.items():
            try:
                otro_cat_id = int(otro_cat_id_str)
            except (TypeError, ValueError):
                continue
            if otro_cat_id == categoria_dataset_id:
                continue
            for sena in clases_dataset_norm & _normalizar(otras_clases):
                contaminadas.append({"sena": sena, "categoria_conflictiva": otro_cat_id})
        fuente = "clases_por_categoria"

    return {
        "categoria_id": categoria_dataset_id,
        "nombre": cat_ds.nombre if cat_ds else "Desconocida",
        "faltantes": faltantes,
        "contaminadas": contaminadas,
        "clases_modelo_categoria": len(clases_modelo_relevantes),
        "clases_en_dataset": len(clases_dataset_norm),
        "fuente_comparacion": fuente,
        "origen_lookup_modelo": origen_lookup,
        "requiere_reentrenar": bool(faltantes) or bool(contaminadas)
    }