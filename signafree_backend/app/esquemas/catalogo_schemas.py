import re
import unicodedata
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

UMBRAL_MIN = 0.1
UMBRAL_MAX = 0.9
TIPOS_CATALOGO = ("ESTATICA", "DINAMICA", "EMERGENCIA", "MIXTA")

CLASES_BASE = frozenset(list("ABCDEFGHIJKLMNÑOPQRSTUVWXYZ") + [str(d) for d in range(10)])

_PATRON_NOMBRE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")


def normalizar_clase(valor: Any) -> str:
    if isinstance(valor, bool):
        raise ValueError("clase booleana: usa comillas en el YAML")
    if isinstance(valor, int):
        valor = str(valor)
    if not isinstance(valor, str):
        raise ValueError(f"clase inválida: {valor!r}")
    n = valor.lower().replace("ñ", "\x00")
    n = "".join(c for c in unicodedata.normalize("NFD", n) if unicodedata.category(c) != "Mn")
    n = n.replace("\x00", "ñ")
    n = re.sub(r"[_\-]+", " ", n)
    n = re.sub(r"\s+", " ", n).strip().upper()
    if not n:
        raise ValueError("clase vacía")
    return n


def _normalizar_lista(valor: Any, campo: str) -> List[str]:
    if valor is None:
        return []
    if not isinstance(valor, (list, tuple, set)):
        raise ValueError(f"{campo} debe ser una lista")
    return [normalizar_clase(v) for v in valor]


def _normalizar_claves(valor: Any, campo: str) -> Dict[str, Any]:
    if valor is None:
        return {}
    if not isinstance(valor, dict):
        raise ValueError(f"{campo} debe ser un mapa")
    salida: Dict[str, Any] = {}
    for k, v in valor.items():
        nk = normalizar_clase(k)
        if nk in salida:
            raise ValueError(f"{campo}: clave duplicada tras normalizar: {nk}")
        salida[nk] = v
    return salida


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConfusionPar(_Base):
    par: str
    frecuencia: float = Field(0.0, ge=0.0, le=1.0)
    severidad: Optional[float] = Field(None, ge=1.0, le=5.0)
    origen: Literal["manual", "auto_detectada"] = "manual"

    @model_validator(mode="before")
    @classmethod
    def _abreviado(cls, v: Any) -> Any:
        if isinstance(v, bool):
            raise ValueError("par booleano: usa comillas")
        if isinstance(v, (str, int)):
            return {"par": v}
        return v

    @field_validator("par", mode="before")
    @classmethod
    def _norm_par(cls, v: Any) -> str:
        return normalizar_clase(v)


class Augmentacion(_Base):
    rotation_range: Optional[float] = Field(None, ge=0.0, le=45.0)
    brightness_range: Optional[Tuple[float, float]] = None
    contrast_range: Optional[Tuple[float, float]] = None
    no_flip: Optional[bool] = None
    no_zoom: Optional[bool] = None
    no_flip_clases: List[str] = Field(default_factory=list)

    @field_validator("brightness_range", "contrast_range")
    @classmethod
    def _rango(cls, v):
        if v is not None and not (0.0 < v[0] <= v[1] <= 3.0):
            raise ValueError("rango inválido: se espera 0 < min <= max <= 3")
        return v

    @field_validator("no_flip_clases", mode="before")
    @classmethod
    def _norm_no_flip(cls, v):
        return _normalizar_lista(v, "no_flip_clases")


class Oversampling(_Base):
    base: float = Field(1.0, ge=1.0, le=10.0)
    por_clase: Dict[str, float] = Field(default_factory=dict)

    @field_validator("por_clase", mode="before")
    @classmethod
    def _norm(cls, v):
        return _normalizar_claves(v, "oversampling.por_clase")

    @field_validator("por_clase")
    @classmethod
    def _rango(cls, v):
        for c, x in v.items():
            if not (1.0 <= x <= 10.0):
                raise ValueError(f"oversampling de '{c}' fuera de [1, 10]")
        return v


class DetalleClase(_Base):
    perfil: Literal["numerico", "emergencia"]
    confusiones_principales: List[str] = Field(default_factory=list)
    caracteristicas_clave: List[str] = Field(default_factory=list)
    penalizacion: float = Field(3.0, ge=1.0, le=5.0)
    diferencias_criticas: Dict[str, str] = Field(default_factory=dict)
    augmentacion: Optional[Augmentacion] = None

    @field_validator("confusiones_principales", mode="before")
    @classmethod
    def _norm_principales(cls, v):
        return _normalizar_lista(v, "confusiones_principales")


class GrupoConfusion(_Base):
    orden: int = Field(ge=0)
    clases: List[str] = Field(min_length=2)
    activo: bool = True

    @field_validator("clases", mode="before")
    @classmethod
    def _norm(cls, v):
        return _normalizar_lista(v, "clases")


class CatalogoConfig(_Base):
    categoria: str
    version: int = Field(1, ge=1)
    tipo: Literal["ESTATICA", "DINAMICA", "EMERGENCIA", "MIXTA"]
    clases: List[str] = Field(min_length=1)
    umbral_por_clase: Dict[str, float] = Field(default_factory=dict)
    confusiones: Dict[str, List[ConfusionPar]] = Field(default_factory=dict)
    augmentacion: Augmentacion = Field(default_factory=Augmentacion)
    oversampling: Oversampling = Field(default_factory=Oversampling)
    penalizacion: float = Field(1.0, ge=1.0, le=5.0)
    detalle: Dict[str, DetalleClase] = Field(default_factory=dict)
    grupos_alta_confusion: List[GrupoConfusion] = Field(default_factory=list)

    @field_validator("categoria", mode="before")
    @classmethod
    def _norm_categoria(cls, v):
        if not isinstance(v, str):
            raise ValueError("categoria debe ser texto")
        n = v.strip().upper()
        if not _PATRON_NOMBRE.match(n):
            raise ValueError("categoria: usa solo A-Z, 0-9 y _ (máx. 64, empieza por letra)")
        return n

    @field_validator("clases", mode="before")
    @classmethod
    def _norm_clases(cls, v):
        return _normalizar_lista(v, "clases")

    @field_validator("umbral_por_clase", "confusiones", "detalle", mode="before")
    @classmethod
    def _norm_claves(cls, v, info: ValidationInfo):
        return _normalizar_claves(v, info.field_name)

    @model_validator(mode="after")
    def _coherencia(self, info: ValidationInfo):
        ctx = info.context or {}
        propias = set(self.clases)
        universo = propias | CLASES_BASE | set(ctx.get("clases_validas") or ())
        errores: List[str] = []

        if len(propias) != len(self.clases):
            dup = sorted({c for c in self.clases if self.clases.count(c) > 1})
            errores.append(f"clases duplicadas: {dup}")

        for c, u in self.umbral_por_clase.items():
            if c not in propias:
                errores.append(f"umbral_por_clase: '{c}' no está en clases")
            if not (UMBRAL_MIN <= u <= UMBRAL_MAX):
                errores.append(f"umbral_por_clase['{c}']={u} fuera de [{UMBRAL_MIN}, {UMBRAL_MAX}]")

        for origen, pares in self.confusiones.items():
            if origen not in propias:
                errores.append(f"confusiones: '{origen}' no está en clases")
            vistos = set()
            for p in pares:
                if p.par == origen:
                    errores.append(f"confusiones['{origen}']: se confunde consigo misma")
                if p.par in vistos:
                    errores.append(f"confusiones['{origen}']: par duplicado '{p.par}'")
                vistos.add(p.par)
                if p.par not in universo:
                    errores.append(f"confusiones['{origen}']: clase inexistente '{p.par}'")

        for c, d in self.detalle.items():
            if c not in propias:
                errores.append(f"detalle: '{c}' no está en clases")
            for p in d.confusiones_principales:
                if p not in universo:
                    errores.append(f"detalle['{c}']: clase inexistente '{p}'")

        for c in self.augmentacion.no_flip_clases:
            if c not in propias:
                errores.append(f"augmentacion.no_flip_clases: '{c}' no está en clases")
        for c in self.oversampling.por_clase:
            if c not in propias:
                errores.append(f"oversampling.por_clase: '{c}' no está en clases")

        ordenes = [g.orden for g in self.grupos_alta_confusion]
        if len(ordenes) != len(set(ordenes)):
            errores.append("grupos_alta_confusion: 'orden' repetido")
        for g in self.grupos_alta_confusion:
            for c in g.clases:
                if c not in universo:
                    errores.append(f"grupos_alta_confusion[{g.orden}]: clase inexistente '{c}'")

        if errores:
            raise ValueError("; ".join(errores))
        return self


class ParConfusionSchema(_Base):
    clase_origen: str
    clase_confundida: str
    frecuencia: float = Field(0.0, ge=0.0, le=1.0)
    severidad: Optional[float] = Field(None, ge=1.0, le=5.0)
    origen: Literal["manual", "auto_detectada"] = "manual"

    @field_validator("clase_origen", "clase_confundida", mode="before")
    @classmethod
    def _norm(cls, v):
        return normalizar_clase(v)

    @model_validator(mode="after")
    def _distintas(self):
        if self.clase_origen == self.clase_confundida:
            raise ValueError("clase_origen y clase_confundida deben ser distintas")
        return self


class ParConfusionRespuesta(ParConfusionSchema):
    model_config = ConfigDict(from_attributes=True, extra="ignore")
    id: int
    catalogo_id: int
    activo: bool = True


class ActualizarCatalogoRequest(_Base):
    yaml: str = Field(min_length=1, max_length=500_000)