import argparse
import logging
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.esquemas.catalogo_schemas import CatalogoConfig
from app.modelos.catalogo_categoria import CatalogoCategoria
from app.servicios import catalogo_categorias as svc

logger = logging.getLogger("migrar_catalogo")

ORDEN_LETRAS = "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ"
NOMBRES = ("NUMEROS", "LETRAS", "COMUNES", "EMERGENCIA")

ALIAS_CATEGORIAS = {
    "NUMEROS": {"numeros", "numero"},
    "LETRAS": {"letras", "alfabeto", "abecedario"},
    "COMUNES": {"comunes", "senas comunes", "palabras comunes", "frases comunes", "vocabulario"},
    "EMERGENCIA": {"emergencia", "emergencias", "senas de emergencia"},
}

OVERSAMPLING = {"NUMEROS": 2.5, "LETRAS": 2.0, "COMUNES": 1.5, "EMERGENCIA": 4.0}
PENALIZACION = {"NUMEROS": 3.0, "LETRAS": 2.5, "COMUNES": 2.0, "EMERGENCIA": 3.5}


def _orden_clase(nombre_cat: str, c: str):
    if nombre_cat == "NUMEROS":
        return (int(c),)
    if nombre_cat == "LETRAS":
        return (ORDEN_LETRAS.index(c),)
    return (c,)


def _categoria_de(c: str, emergencia: set) -> str:
    if c.isdigit():
        return "NUMEROS"
    if len(c) == 1 and c.isalpha():
        return "LETRAS"
    if c in emergencia:
        return "EMERGENCIA"
    return "COMUNES"


def _unico(seq, excluir: str) -> List[str]:
    vistos, salida = set(), []
    for x in seq:
        if x != excluir and x not in vistos:
            vistos.add(x)
            salida.append(x)
    return salida


def generar_configs(cfg) -> Dict[str, CatalogoConfig]:
    orig = svc.constantes_originales()
    comunes, numericas, emerg = orig["confusiones"], orig["numericas"], orig["emergencia"]
    grupos, no_flip = orig["grupos"], orig["no_flip"]

    emergencia = {cfg._clave(s) for s in cfg.SENAS_EMERGENCIA}
    alias_numeros = {cfg._clave(s) for s in cfg.NOMBRES_NUMEROS_TEXTO}
    todas = set(comunes) | set(numericas) | set(emerg) | set(no_flip) | {x for g in grupos for x in g}
    for conjunto in (cfg.SENAS_ESTATICAS, cfg.SENAS_VERIFICADAS_DINAMICAS, cfg.SENAS_EMERGENCIA):
        todas |= {cfg._clave(s) for s in conjunto}
    todas -= alias_numeros

    por_cat: Dict[str, List[str]] = {n: [] for n in NOMBRES}
    for c in todas:
        por_cat[_categoria_de(c, emergencia)].append(c)
    for n in NOMBRES:
        por_cat[n].sort(key=lambda c, n=n: _orden_clase(n, c))

    grupos_por_cat: Dict[str, List[dict]] = {n: [] for n in NOMBRES}
    for orden, g in enumerate(grupos):
        dueno = _categoria_de(min(g), emergencia)
        grupos_por_cat[dueno].append({"orden": orden, "clases": sorted(g)})

    base = cfg.CONFIG_SENAS
    configs: Dict[str, CatalogoConfig] = {}
    for nombre in NOMBRES:
        clases = por_cat[nombre]
        tipos = {cfg.detectar_tipo_sena(c) for c in clases}
        tipo = tipos.pop() if len(tipos) == 1 else "MIXTA"
        tipo_ref = tipo if tipo in base else "ESTATICA"

        detalle: Dict[str, Any] = {}
        for c in clases:
            if c in numericas:
                d, perfil = numericas[c], "numerico"
            elif c in emerg:
                d, perfil = emerg[c], "emergencia"
            else:
                continue
            item: Dict[str, Any] = {
                "perfil": perfil,
                "confusiones_principales": list(d.get("confusiones_principales", [])),
                "caracteristicas_clave": list(d.get("caracteristicas_clave", [])),
                "penalizacion": d.get("penalizacion", 3.0),
                "diferencias_criticas": dict(d.get("diferencias_criticas", {})),
            }
            if "augmentation_especial" in d:
                item["augmentacion"] = {k: v for k, v in d["augmentation_especial"].items()}
            detalle[c] = item

        flip = [c for c in clases if c in no_flip]
        datos = {
            "categoria": nombre,
            "version": 1,
            "tipo": tipo,
            "clases": clases,
            "umbral_por_clase": {c: base[cfg.detectar_tipo_sena(c)]["umbral_confianza"] for c in clases},
            "confusiones": {c: [{"par": p} for p in _unico(comunes[c], c)] for c in clases if comunes.get(c)},
            "augmentacion": {
                "rotation_range": base[tipo_ref]["augmentation_rotation"],
                "brightness_range": list(base[tipo_ref]["augmentation_brightness"]),
                "no_flip": len(flip) == len(clases),
                "no_flip_clases": [] if len(flip) == len(clases) else flip,
            },
            "oversampling": {"base": OVERSAMPLING[nombre]},
            "penalizacion": PENALIZACION[nombre],
            "detalle": detalle,
            "grupos_alta_confusion": grupos_por_cat[nombre],
        }
        configs[nombre] = datos

    universo = set(todas)
    return {n: CatalogoConfig.model_validate(d, context={"clases_validas": universo}) for n, d in configs.items()}


def _plano(texto: str) -> str:
    n = unicodedata.normalize("NFD", str(texto).lower().replace("ñ", "n"))
    return " ".join("".join(c for c in n if unicodedata.category(c) != "Mn").split())


def _resolver_categoria_id(db, nombre: str, mapa: Dict[str, int]) -> Optional[int]:
    if nombre in mapa:
        return mapa[nombre]
    try:
        from app.modelos.categoria import Categoria
        for cat_id, cat_nombre in db.query(Categoria.id, Categoria.nombre):
            if _plano(cat_nombre) in ALIAS_CATEGORIAS[nombre]:
                return cat_id
    except Exception as e:
        logger.warning(f"No se pudo consultar la tabla categorias: {e}")
    return None


def migrar(db, directorio: Path, cfg=None, mapa: Optional[Dict[str, int]] = None, forzar: bool = False, solo_yaml: bool = False) -> Dict[str, Any]:
    if cfg is None:
        from app.servicios import config_tipo_senas as cfg
    directorio = Path(directorio)
    mapa = mapa or {}
    configs = generar_configs(cfg)
    resumen: Dict[str, Any] = {"yaml_creados": [], "yaml_existentes": [], "bd_insertados": [], "bd_omitidos": [], "errores": {}, "sin_categoria": []}

    universo = set().union(*(set(c.clases) for c in configs.values()))
    for nombre, config in configs.items():
        ruta = directorio / f"{nombre}.yaml"
        if forzar or not ruta.exists():
            if svc.escribir_yaml_archivo(nombre, svc.config_a_yaml(config), directorio):
                resumen["yaml_creados"].append(nombre)
            else:
                resumen["errores"][nombre] = "no se pudo escribir el YAML"
                continue
        else:
            resumen["yaml_existentes"].append(nombre)

        if solo_yaml or db is None:
            continue
        try:
            config_arch = svc.cargar_catalogo_desde_yaml(ruta, universo)
            existente = db.query(CatalogoCategoria).filter(CatalogoCategoria.nombre == nombre).first()
            if existente is not None and not forzar:
                resumen["bd_omitidos"].append(nombre)
                continue
            categoria_id = existente.categoria_id if existente else _resolver_categoria_id(db, nombre, mapa)
            if categoria_id is None:
                resumen["sin_categoria"].append(nombre)
                logger.warning(f"{nombre}: sin Categoria asociada. Vincúlala con --mapa {nombre}=<id>")
            svc.guardar_catalogo_en_bd(db, categoria_id, config_arch, ruta)
            resumen["bd_insertados"].append(nombre)
        except svc.CatalogoError as e:
            db.rollback()
            logger.error(f"{nombre}: {e}")
            resumen["errores"][nombre] = str(e)
    return resumen


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Migra constantes a YAML y BD")
    ap.add_argument("--directorio", default=str(svc.directorio_catalogos()))
    ap.add_argument("--solo-yaml", action="store_true")
    ap.add_argument("--forzar", action="store_true")
    ap.add_argument("--mapa", nargs="*", default=[], metavar="NOMBRE=ID")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    mapa = {}
    for par in args.mapa:
        k, _, v = par.partition("=")
        mapa[k.strip().upper()] = int(v)

    db = None
    if not args.solo_yaml:
        from app.utilidades.base_datos import SessionOwner
        db = SessionOwner()
    try:
        r = migrar(db, Path(args.directorio), mapa=mapa, forzar=args.forzar, solo_yaml=args.solo_yaml)
    finally:
        if db is not None:
            db.close()
    for k, v in r.items():
        print(f"{k}: {v}")
    return 1 if r["errores"] else 0


if __name__ == "__main__":
    sys.exit(main())