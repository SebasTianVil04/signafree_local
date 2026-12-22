import copy
import hashlib
import logging
import os
import re
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import yaml
from pydantic import ValidationError

from app.esquemas.catalogo_schemas import (
    CLASES_BASE,
    CatalogoConfig,
    ConfusionPar,
    ParConfusionSchema,
    normalizar_clase,
)
from app.modelos.catalogo_categoria import CatalogoCategoria, ParConfusion

logger = logging.getLogger(__name__)

ENV_FLAG = "USAR_CATALOGO_YAML"
ENV_DIRECTORIO = "CATALOGOS_DIR"
CACHE_TTL_SEGUNDOS = 300


class CatalogoError(Exception):
    pass


class CatalogoInvalidoError(CatalogoError):
    pass


class CatalogoNoEncontradoError(CatalogoError):
    pass


class ConflictoCatalogoError(CatalogoError):
    pass


def usar_catalogo_yaml() -> bool:
    return os.getenv(ENV_FLAG, "true").strip().lower() not in ("false", "0", "no", "off", "")


def directorio_catalogos() -> Path:
    return Path(os.getenv(ENV_DIRECTORIO, "catalogos"))


_CABECERA_YAML = (
    "# Catálogo de señas.\n"
    "# Las clases van SIEMPRE entre comillas ('NO', '0', 'Y').\n"
    "# Sube `version` en cada cambio.\n"
)

class _FlowList(list):
    pass

class _Dumper(yaml.SafeDumper):
    pass

_Dumper.add_representer(
    _FlowList,
    lambda d, data: d.represent_sequence("tag:yaml.org,2002:seq", list(data), flow_style=True),
)

def _preparar(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _preparar(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        if all(not isinstance(x, (dict, list, tuple)) for x in obj):
            return _FlowList(obj)
        return [_preparar(x) for x in obj]
    return obj

def _limpiar_aug(d: Dict[str, Any]) -> Dict[str, Any]:
    if not d.get("no_flip_clases"):
        d.pop("no_flip_clases", None)
    return d

def _par_a_yaml(p: ConfusionPar) -> Any:
    if p.frecuencia == 0.0 and p.severidad is None and p.origen == "manual":
        return p.par
    d: Dict[str, Any] = {"par": p.par}
    if p.frecuencia:
        d["frecuencia"] = p.frecuencia
    if p.severidad is not None:
        d["severidad"] = p.severidad
    if p.origen != "manual":
        d["origen"] = p.origen
    return d

def config_a_yaml(config: CatalogoConfig, solo_manual: bool = False) -> str:
    confusiones: Dict[str, Any] = {}
    for origen, pares in config.confusiones.items():
        usados = [p for p in pares if not solo_manual or p.origen == "manual"]
        if usados:
            confusiones[origen] = [_par_a_yaml(p) for p in usados]

    datos: Dict[str, Any] = {
        "categoria": config.categoria,
        "version": config.version,
        "tipo": config.tipo,
        "clases": list(config.clases),
        "umbral_por_clase": dict(config.umbral_por_clase),
        "confusiones": confusiones,
        "augmentacion": _limpiar_aug(config.augmentacion.model_dump(mode="json", exclude_none=True)),
        "oversampling": {k: v for k, v in config.oversampling.model_dump(mode="json").items() if k == "base" or v},
        "penalizacion": config.penalizacion,
    }
    if config.detalle:
        detalle = {}
        for c, d in config.detalle.items():
            dd = d.model_dump(mode="json", exclude_none=True)
            if "augmentacion" in dd:
                _limpiar_aug(dd["augmentacion"])
            detalle[c] = dd
        datos["detalle"] = detalle
    if config.grupos_alta_confusion:
        datos["grupos_alta_confusion"] = [
            g.model_dump(mode="json", exclude_defaults=False) if not g.activo else {"orden": g.orden, "clases": list(g.clases)}
            for g in config.grupos_alta_confusion
        ]
    cuerpo = yaml.dump(
        _preparar(datos),
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=160,
    )
    return _CABECERA_YAML + cuerpo

def _resumir_errores(exc: ValidationError) -> str:
    partes = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e["loc"]) or "(raíz)"
        partes.append(f"{loc}: {e['msg']}")
    return "; ".join(partes[:10])

def parsear_yaml(texto: str, clases_validas: Optional[Iterable[str]] = None) -> CatalogoConfig:
    try:
        datos = yaml.safe_load(texto)
    except yaml.YAMLError as e:
        raise CatalogoInvalidoError(f"YAML corrupto: {e}") from e
    if not isinstance(datos, dict):
        raise CatalogoInvalidoError("El YAML debe ser un mapa en la raíz")
    try:
        return CatalogoConfig.model_validate(datos, context={"clases_validas": set(clases_validas or ())})
    except ValidationError as e:
        raise CatalogoInvalidoError(_resumir_errores(e)) from e

def _universo_directorio(directorio: Path) -> Set[str]:
    universo: Set[str] = set()
    for p in sorted(Path(directorio).glob("*.yaml")):
        try:
            datos = yaml.safe_load(p.read_text(encoding="utf-8"))
            for c in (datos or {}).get("clases", []):
                try:
                    universo.add(normalizar_clase(c))
                except ValueError:
                    continue
        except Exception:
            continue
    return universo

def cargar_catalogo_desde_yaml(path: Any, clases_validas: Optional[Iterable[str]] = None) -> CatalogoConfig:
    ruta = Path(path)
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError as e:
        raise CatalogoError(f"No se pudo leer {ruta}: {e}") from e
    if clases_validas is None:
        clases_validas = _universo_directorio(ruta.parent)
    return parsear_yaml(texto, clases_validas)

def escribir_yaml_archivo(nombre: str, texto: str, directorio: Optional[Path] = None) -> bool:
    destino_dir = Path(directorio) if directorio else directorio_catalogos()
    try:
        destino_dir.mkdir(parents=True, exist_ok=True)
        destino = destino_dir / f"{nombre}.yaml"
        tmp = destino.with_name(destino.name + ".tmp")
        tmp.write_text(texto, encoding="utf-8")
        os.replace(tmp, destino)
        return True
    except OSError as e:
        logger.error(f"No se pudo escribir el YAML de '{nombre}': {e}")
        return False

def listar_catalogos(db) -> List[CatalogoCategoria]:
    return db.query(CatalogoCategoria).order_by(CatalogoCategoria.nombre).all()

def obtener_fila_catalogo(db, categoria_id: int) -> CatalogoCategoria:
    fila = db.query(CatalogoCategoria).filter(CatalogoCategoria.categoria_id == categoria_id).first()
    if fila is None:
        raise CatalogoNoEncontradoError(f"No hay catálogo para la categoría {categoria_id}")
    return fila

def universo_clases(db) -> Set[str]:
    universo: Set[str] = set(CLASES_BASE)
    for (cfg,) in db.query(CatalogoCategoria.config_json).filter(CatalogoCategoria.activo == True):
        universo.update((cfg or {}).get("clases", []))
    return universo

def _config_desde_json(datos: Dict[str, Any], universo: Iterable[str]) -> CatalogoConfig:
    return CatalogoConfig.model_validate(datos, context={"clases_validas": set(universo)})

def _verificar_clases_disjuntas(db, config: CatalogoConfig) -> None:
    propias = set(config.clases)
    for nombre, cfg in db.query(CatalogoCategoria.nombre, CatalogoCategoria.config_json).filter(
        CatalogoCategoria.nombre != config.categoria, CatalogoCategoria.activo == True
    ):
        comunes = propias & set((cfg or {}).get("clases", []))
        if comunes:
            raise ConflictoCatalogoError(f"Las clases {sorted(comunes)} ya pertenecen al catálogo '{nombre}'")

def _sincronizar_pares(db, fila: CatalogoCategoria, config: CatalogoConfig) -> CatalogoConfig:
    existentes = {(p.clase_origen, p.clase_confundida): p for p in db.query(ParConfusion).filter(ParConfusion.catalogo_id == fila.id)}
    deseados: Dict[Tuple[str, str], ConfusionPar] = {(o, p.par): p for o, ps in config.confusiones.items() for p in ps}
    
    for (origen, conf), par in deseados.items():
        fila_par = existentes.get((origen, conf))
        if fila_par is None:
            fila_par = db.query(ParConfusion).filter(ParConfusion.clase_origen == origen, ParConfusion.clase_confundida == conf).first()
            if fila_par is not None:
                fila_par.catalogo_id = fila.id
        if fila_par is None:
            db.add(ParConfusion(
                catalogo_id=fila.id, clase_origen=origen, clase_confundida=conf,
                frecuencia=par.frecuencia, severidad=par.severidad, origen=par.origen, activo=True,
            ))
        else:
            fila_par.frecuencia = par.frecuencia
            fila_par.severidad = par.severidad
            fila_par.origen = par.origen
            fila_par.activo = True
            
    for clave, fila_par in existentes.items():
        if clave not in deseados and fila_par.origen == "manual":
            db.delete(fila_par)
    db.flush()

    confusiones = {o: list(ps) for o, ps in config.confusiones.items()}
    autos = db.query(ParConfusion).filter(
        ParConfusion.catalogo_id == fila.id,
        ParConfusion.origen == "auto_detectada",
        ParConfusion.activo == True,
    ).order_by(ParConfusion.id)
    
    for a in autos:
        if a.clase_origen not in config.clases:
            continue
        if any(p.par == a.clase_confundida for p in confusiones.get(a.clase_origen, [])):
            continue
        confusiones.setdefault(a.clase_origen, []).append(
            ConfusionPar(par=a.clase_confundida, frecuencia=a.frecuencia, severidad=a.severidad, origen="auto_detectada")
        )
    return config.model_copy(update={"confusiones": confusiones})

def guardar_catalogo_en_bd(db, categoria_id: Optional[int], config: CatalogoConfig, yaml_path: Optional[Any] = None, *, yaml_texto: Optional[str] = None) -> CatalogoCategoria:
    _verificar_clases_disjuntas(db, config)
    if yaml_texto is not None:
        texto = yaml_texto
    elif yaml_path is not None and Path(yaml_path).is_file():
        texto = Path(yaml_path).read_text(encoding="utf-8")
    else:
        texto = config_a_yaml(config)

    fila = None
    if categoria_id is not None:
        fila = db.query(CatalogoCategoria).filter(CatalogoCategoria.categoria_id == categoria_id).first()
    if fila is None:
        fila = db.query(CatalogoCategoria).filter(CatalogoCategoria.nombre == config.categoria).first()
        if fila is not None and categoria_id is not None and fila.categoria_id not in (None, categoria_id):
            raise ConflictoCatalogoError(f"El catálogo '{config.categoria}' ya está vinculado a la categoría {fila.categoria_id}")
    else:
        otra = db.query(CatalogoCategoria.id).filter(CatalogoCategoria.nombre == config.categoria, CatalogoCategoria.id != fila.id).first()
        if otra is not None:
            raise ConflictoCatalogoError(f"Ya existe otro catálogo llamado '{config.categoria}'")

    if fila is None:
        fila = CatalogoCategoria(categoria_id=categoria_id, nombre=config.categoria, version=config.version, yaml_raw=texto, config_json={}, activo=True)
        db.add(fila)
        db.flush()
    else:
        fila.nombre = config.categoria
        fila.version = config.version
        fila.yaml_raw = texto
        fila.activo = True
        if categoria_id is not None:
            fila.categoria_id = categoria_id

    config_final = _sincronizar_pares(db, fila, config)
    fila.config_json = config_final.model_dump(mode="json")
    db.commit()
    invalidar_cache(None)
    return fila

_cache: Dict[int, Tuple[float, Optional[CatalogoConfig]]] = {}
_lock_cache = threading.RLock()
_reloj = time.monotonic

def invalidar_cache(categoria_id: Optional[int] = None) -> None:
    with _lock_cache:
        if categoria_id is None:
            _cache.clear()
        else:
            _cache.pop(categoria_id, None)

def obtener_catalogo(db, categoria_id: int) -> Optional[CatalogoConfig]:
    ahora = _reloj()
    with _lock_cache:
        entrada = _cache.get(categoria_id)
        if entrada is not None and ahora - entrada[0] < CACHE_TTL_SEGUNDOS:
            return entrada[1]
    fila = db.query(CatalogoCategoria).filter(CatalogoCategoria.categoria_id == categoria_id, CatalogoCategoria.activo == True).first()
    config = _config_desde_json(fila.config_json, universo_clases(db)) if fila else None
    with _lock_cache:
        _cache[categoria_id] = (ahora, config)
    return config

_REFS: Dict[str, Any] = {}
_ORIG: Dict[str, Any] = {}
_lock_runtime = threading.RLock()
_estado: Dict[str, Any] = {"clases": {}, "severidad": {}, "categorias": []}

def registrar_constantes(*, confusiones, numericas, emergencia, grupos, no_flip) -> None:
    with _lock_runtime:
        _REFS.update(confusiones=confusiones, numericas=numericas, emergencia=emergencia, grupos=grupos, no_flip=no_flip)
        _ORIG.clear()
        _ORIG.update({k: copy.deepcopy(v) for k, v in _REFS.items()})

def constantes_originales() -> Dict[str, Any]:
    with _lock_runtime:
        return copy.deepcopy(_ORIG)

def _detalle_a_dict(d) -> Dict[str, Any]:
    salida: Dict[str, Any] = {
        "confusiones_principales": list(d.confusiones_principales),
        "caracteristicas_clave": list(d.caracteristicas_clave),
        "penalizacion": d.penalizacion,
        "diferencias_criticas": dict(d.diferencias_criticas),
    }
    if d.perfil == "numerico" and d.augmentacion is not None:
        aug = d.augmentacion.model_dump(exclude_none=True, exclude={"no_flip_clases"})
        salida["augmentation_especial"] = {k: (tuple(v) if k.endswith("_range") and isinstance(v, (list, tuple)) else v) for k, v in aug.items()}
    return salida

def calcular_overlay(orig: Dict[str, Any], configs: List[CatalogoConfig]) -> Dict[str, Any]:
    conf = copy.deepcopy(orig["confusiones"])
    num = copy.deepcopy(orig["numericas"])
    emer = copy.deepcopy(orig["emergencia"])
    grupos = {i: set(g) for i, g in enumerate(orig["grupos"])}
    no_flip = set(orig["no_flip"])
    indice: Dict[str, Dict[str, Any]] = {}
    severidad: Dict[Tuple[str, str], float] = {}

    for cfg in sorted(configs, key=lambda c: c.categoria):
        for c in cfg.clases:
            conf.pop(c, None)
            num.pop(c, None)
            emer.pop(c, None)
            no_flip.discard(c)
            indice[c] = {
                "categoria": cfg.categoria,
                "tipo": cfg.tipo,
                "umbral": cfg.umbral_por_clase.get(c),
                "oversampling": cfg.oversampling.por_clase.get(c, cfg.oversampling.base),
                "penalizacion": cfg.penalizacion,
            }
        for c, pares in cfg.confusiones.items():
            conf[c] = [p.par for p in pares]
            for p in pares:
                if p.severidad is not None:
                    severidad[(c, p.par)] = p.severidad
        for c, d in cfg.detalle.items():
            (num if d.perfil == "numerico" else emer)[c] = _detalle_a_dict(d)
        if cfg.augmentacion.no_flip:
            no_flip.update(cfg.clases)
        no_flip.update(cfg.augmentacion.no_flip_clases)
        for g in cfg.grupos_alta_confusion:
            if g.activo:
                grupos[g.orden] = set(g.clases)
            else:
                grupos.pop(g.orden, None)

    for a, lista in list(conf.items()):
        for b in list(lista):
            conf.setdefault(b, [])
            if a not in conf[b]:
                conf[b].append(a)

    return {
        "confusiones": conf, "numericas": num, "emergencia": emer,
        "grupos": [grupos[k] for k in sorted(grupos)], "no_flip": no_flip,
        "_indice": indice, "_severidad": severidad, "_categorias": sorted(c.categoria for c in configs),
    }

def _volcar(destino: Any, nuevo: Any) -> None:
    if isinstance(destino, dict):
        for k in [k for k in destino if k not in nuevo]:
            del destino[k]
        destino.update(nuevo)
    elif isinstance(destino, list):
        destino[:] = nuevo
    elif isinstance(destino, set):
        destino.difference_update(destino - nuevo)
        destino.update(nuevo)

def restaurar_constantes() -> None:
    with _lock_runtime:
        for k, ref in _REFS.items():
            _volcar(ref, copy.deepcopy(_ORIG[k]))
        _estado.update(clases={}, severidad={}, categorias=[])

def aplicar_catalogos(configs: List[CatalogoConfig]) -> Dict[str, Any]:
    with _lock_runtime:
        if not _REFS:
            return {"aplicado": False, "motivo": "constantes_no_registradas"}
        if not usar_catalogo_yaml():
            restaurar_constantes()
            return {"aplicado": False, "motivo": f"{ENV_FLAG}=false"}
        if not configs:
            restaurar_constantes()
            return {"aplicado": False, "motivo": "sin_catalogos"}
        overlay = calcular_overlay(_ORIG, configs)
        for k in _REFS:
            _volcar(_REFS[k], overlay[k])
        _estado.update(clases=overlay["_indice"], severidad=overlay["_severidad"], categorias=overlay["_categorias"])
        return {"aplicado": True, "categorias": overlay["_categorias"], "clases": len(overlay["_indice"])}

def obtener_umbral_clase(nombre: str, default: Optional[float] = None) -> Optional[float]:
    try:
        entrada = _estado["clases"].get(normalizar_clase(nombre))
    except ValueError:
        return default
    return default if not entrada or entrada["umbral"] is None else entrada["umbral"]

def obtener_oversampling_clase(nombre: str, default: float = 1.0) -> float:
    try:
        entrada = _estado["clases"].get(normalizar_clase(nombre))
    except ValueError:
        return default
    return default if not entrada else entrada["oversampling"]

def estado_runtime() -> Dict[str, Any]:
    return {
        "flag": usar_catalogo_yaml(),
        "categorias_activas": list(_estado["categorias"]),
        "clases_cubiertas": len(_estado["clases"]),
    }

def cargar_configs_activas(db) -> List[CatalogoConfig]:
    filas = db.query(CatalogoCategoria).filter(CatalogoCategoria.activo == True).all()
    universo: Set[str] = set(CLASES_BASE)
    for f in filas:
        universo.update((f.config_json or {}).get("clases", []))
    configs = []
    for f in filas:
        try:
            configs.append(_config_desde_json(f.config_json, universo))
        except ValidationError as e:
            logger.error(f"Catálogo '{f.nombre}' en BD inválido, se usa el fallback Python: {_resumir_errores(e)}")
    return configs

def cargar_configs_desde_directorio(directorio: Optional[Path] = None) -> List[CatalogoConfig]:
    directorio = Path(directorio) if directorio else directorio_catalogos()
    configs: List[CatalogoConfig] = []
    if not directorio.is_dir():
        return configs
    universo = _universo_directorio(directorio)
    for p in sorted(directorio.glob("*.yaml")):
        try:
            configs.append(cargar_catalogo_desde_yaml(p, universo))
        except CatalogoError as e:
            logger.error(f"YAML inválido {p.name}: {e}")
    return configs

def recargar_runtime(db) -> Dict[str, Any]:
    resultado = aplicar_catalogos(cargar_configs_activas(db))
    return {**resultado, **estado_runtime()}


def _clave_catalogo(nombre_categoria: str) -> str:
    # Misma normalización que el nombre de catálogo: "Profesiones y Oficios" -> "PROFESIONES_Y_OFICIOS".
    texto = unicodedata.normalize("NFKD", str(nombre_categoria)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", texto).strip("_").upper()


def _severidad_escala_catalogo(severidad_detectada: Any) -> float:
    # El detector entrega severidad en [0, 1]; el catálogo la guarda en [1, 5].
    try:
        valor = float(severidad_detectada)
    except (TypeError, ValueError):
        valor = 0.0
    return round(1.0 + 4.0 * min(1.0, max(0.0, valor)), 2)


def aplicar_pares_auto_detectados(
    db,
    nombre_categoria: str,
    pares: List[Dict[str, Any]],
    modelo_origen: Optional[str] = None,
) -> Dict[str, Any]:
    """Añade pares detectados en el entrenamiento al catálogo activo de la categoría.

    Los pares se guardan con origen 'auto_detectada' dentro de la configuración de la BD
    (fuente de verdad), se sube la versión y se recarga el runtime. No modifica pares
    manuales, no repite pares existentes y omite clases que no pertenecen al catálogo.
    """
    clave = _clave_catalogo(nombre_categoria)
    fila = next(
        (f for f in db.query(CatalogoCategoria).filter(CatalogoCategoria.activo == True).all()
         if (f.nombre or "").upper() == clave),
        None,
    )
    if fila is None or not fila.config_json:
        return {"categoria": nombre_categoria, "aplicados": [], "omitidos": [], "motivo": "sin catálogo activo"}

    config = _config_desde_json(fila.config_json, universo_clases(db))
    clases = set(config.clases)
    existentes = {(origen, p.par) for origen, lista in config.confusiones.items() for p in lista}

    nuevas: Dict[str, List[ConfusionPar]] = {k: list(v) for k, v in config.confusiones.items()}
    aplicados: List[Dict[str, Any]] = []
    omitidos: List[Dict[str, Any]] = []

    for par in pares:
        try:
            origen = normalizar_clase(par.get("clase_origen", ""))
            destino = normalizar_clase(par.get("clase_confundida", ""))
        except ValueError:
            omitidos.append({"par": par, "motivo": "clase inválida"})
            continue
        if origen == destino:
            omitidos.append({"origen": origen, "confundida": destino, "motivo": "misma clase"})
            continue
        if origen not in clases or destino not in clases:
            omitidos.append({"origen": origen, "confundida": destino, "motivo": "clase fuera del catálogo"})
            continue
        if (origen, destino) in existentes:
            omitidos.append({"origen": origen, "confundida": destino, "motivo": "ya registrado"})
            continue

        frecuencia = min(1.0, max(0.0, float(par.get("frecuencia", 0.0) or 0.0)))
        nuevas.setdefault(origen, []).append(ConfusionPar(
            par=destino,
            frecuencia=round(frecuencia, 4),
            severidad=_severidad_escala_catalogo(par.get("severidad")),
            origen="auto_detectada",
        ))
        existentes.add((origen, destino))
        aplicados.append({"origen": origen, "confundida": destino})

    if not aplicados:
        return {"categoria": nombre_categoria, "aplicados": [], "omitidos": omitidos, "motivo": "sin pares nuevos"}

    nueva_version = max(config.version, fila.version or 0) + 1
    config_nueva = config.model_copy(update={"version": nueva_version, "confusiones": nuevas})
    texto = config_a_yaml(config_nueva)
    guardar_catalogo_en_bd(db, fila.categoria_id, config_nueva, yaml_texto=texto)
    db.commit()
    recargar_runtime(db)

    logger.info(
        f"[AUTO-APRENDIZAJE] '{nombre_categoria}': {len(aplicados)} pares nuevos, versión {nueva_version}"
        + (f" (modelo {modelo_origen})" if modelo_origen else "")
    )
    return {"categoria": nombre_categoria, "version": nueva_version, "aplicados": aplicados, "omitidos": omitidos}

def inicializar_catalogos(db=None, directorio: Optional[Path] = None) -> Dict[str, Any]:
    try:
        if not usar_catalogo_yaml():
            restaurar_constantes()
            return {"fuente": "python", "motivo": f"{ENV_FLAG}=false"}

        configs: List[CatalogoConfig] = []
        try:
            propia = db is None
            if propia:
                from app.utilidades.base_datos import SessionOwner
                db = SessionOwner()
            try:
                configs = cargar_configs_activas(db)
            finally:
                if propia:
                    db.close()
        except Exception as e:
            logger.error(f"No se pudieron leer los catálogos de la BD: {e}")

        fuente = "bd" if configs else "python"
        en_bd = {c.categoria for c in configs}
        faltantes = [c for c in cargar_configs_desde_directorio(directorio) if c.categoria not in en_bd]
        if faltantes:
            configs += faltantes
            fuente = "bd+yaml" if en_bd else "yaml"

        resultado = aplicar_catalogos(configs)
        return {"fuente": fuente, **resultado}
    except Exception as e:
        logger.error(f"Fallo inicializando catálogos; se usa el fallback Python: {e}")
        try:
            restaurar_constantes()
        except Exception:
            pass
        return {"fuente": "python", "error": str(e)}

def _hash(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()

def _publicar_cambios(db, filas: Iterable[CatalogoCategoria]) -> bool:
    ok = True
    for f in filas:
        ok = escribir_yaml_archivo(f.nombre, f.yaml_raw) and ok
        invalidar_cache(f.categoria_id)
    try:
        recargar_runtime(db)
    except Exception as e:
        logger.error(f"No se pudo recargar el catálogo en memoria: {e}")
    return ok

def actualizar_catalogo_desde_yaml(db, categoria_id: int, texto: str) -> Tuple[CatalogoCategoria, bool]:
    from app.modelos.categoria import Categoria
    config = parsear_yaml(texto, universo_clases(db))
    fila = db.query(CatalogoCategoria).filter(CatalogoCategoria.categoria_id == categoria_id).first()
    if fila is None:
        if db.get(Categoria, categoria_id) is None:
            raise CatalogoNoEncontradoError(f"La categoría {categoria_id} no existe")
    elif config.version <= fila.version:
        raise ConflictoCatalogoError(f"version {config.version} no supera la actual ({fila.version}); increméntala")
    fila = guardar_catalogo_en_bd(db, categoria_id, config, yaml_texto=texto)
    return fila, _publicar_cambios(db, [fila])

def _catalogo_de_clase(db, clase: str) -> Optional[CatalogoCategoria]:
    for f in db.query(CatalogoCategoria).filter(CatalogoCategoria.activo == True):
        if clase in (f.config_json or {}).get("clases", []):
            return f
    return None

def _reconstruir(db, fila: CatalogoCategoria, universo: Set[str]) -> None:
    cfg = _config_desde_json(fila.config_json, universo)
    confusiones: Dict[str, List[ConfusionPar]] = {}
    filas_par = db.query(ParConfusion).filter(ParConfusion.catalogo_id == fila.id, ParConfusion.activo == True).order_by(ParConfusion.id)
    for r in filas_par:
        confusiones.setdefault(r.clase_origen, []).append(
            ConfusionPar(par=r.clase_confundida, frecuencia=r.frecuencia, severidad=r.severidad, origen=r.origen)
        )
    nuevo = cfg.model_copy(update={"confusiones": confusiones, "version": fila.version + 1})
    fila.version = nuevo.version
    fila.config_json = nuevo.model_dump(mode="json")
    fila.yaml_raw = config_a_yaml(nuevo, solo_manual=True)

def agregar_par_confusion(db, categoria_id: int, par: ParConfusionSchema) -> ParConfusion:
    fila = obtener_fila_catalogo(db, categoria_id)
    universo = universo_clases(db)
    if par.clase_origen not in (fila.config_json or {}).get("clases", []):
        raise CatalogoInvalidoError(f"'{par.clase_origen}' no pertenece al catálogo '{fila.nombre}'")
    if par.clase_confundida not in universo:
        raise CatalogoInvalidoError(f"Clase inexistente: '{par.clase_confundida}'")

    existente = db.query(ParConfusion).filter(ParConfusion.clase_origen == par.clase_origen, ParConfusion.clase_confundida == par.clase_confundida).first()
    if existente is not None:
        raise ConflictoCatalogoError(f"El par {par.clase_origen}->{par.clase_confundida} ya existe")

    nueva = ParConfusion(
        catalogo_id=fila.id, clase_origen=par.clase_origen, clase_confundida=par.clase_confundida,
        frecuencia=par.frecuencia, severidad=par.severidad, origen=par.origen, activo=True,
    )
    db.add(nueva)
    afectados = {fila.id: fila}
    otro = _catalogo_de_clase(db, par.clase_confundida)
    inverso_existe = db.query(ParConfusion.id).filter(ParConfusion.clase_origen == par.clase_confundida, ParConfusion.clase_confundida == par.clase_origen).first()
    if otro is not None and inverso_existe is None:
        db.add(ParConfusion(
            catalogo_id=otro.id, clase_origen=par.clase_confundida, clase_confundida=par.clase_origen,
            frecuencia=par.frecuencia, severidad=par.severidad, origen=par.origen, activo=True,
        ))
        afectados[otro.id] = otro
    db.flush()

    for f in afectados.values():
        _reconstruir(db, f, universo)
    db.commit()
    _publicar_cambios(db, afectados.values())
    return nueva

def eliminar_par_confusion(db, categoria_id: int, par_id: int) -> None:
    fila = obtener_fila_catalogo(db, categoria_id)
    par = db.query(ParConfusion).filter(ParConfusion.id == par_id, ParConfusion.catalogo_id == fila.id).first()
    if par is None:
        raise CatalogoNoEncontradoError(f"El par {par_id} no existe en el catálogo '{fila.nombre}'")

    universo = universo_clases(db)
    afectados = {fila.id: fila}
    inverso = db.query(ParConfusion).filter(ParConfusion.clase_origen == par.clase_confundida, ParConfusion.clase_confundida == par.clase_origen).first()
    if inverso is not None:
        otro = db.get(CatalogoCategoria, inverso.catalogo_id)
        if otro is not None:
            afectados[otro.id] = otro
        db.delete(inverso)
    db.delete(par)
    db.flush()

    for f in afectados.values():
        _reconstruir(db, f, universo)
    db.commit()
    _publicar_cambios(db, afectados.values())