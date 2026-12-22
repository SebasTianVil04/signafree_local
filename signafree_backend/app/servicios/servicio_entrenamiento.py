import os
os.environ['CUBLAS_WORKSPACE_CONFIG'] = ':4096:8'

import re
import gc
import json
import random
import logging
import redis
from pathlib import Path
from threading import Lock
from datetime import datetime
from contextlib import ExitStack, contextmanager
from typing import Dict, Any, List, Optional, Set, Tuple

import torch
import numpy as np
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from sqlalchemy import text
from sqlalchemy.orm import Session
from sklearn.model_selection import StratifiedShuffleSplit, StratifiedGroupKFold

from app.servicios.drive_service import (
    respaldar_modelo_en_drive,
    descargar_videos_temporalmente,
    limpiar_carpeta_temporal
)
from app.servicios.extractor_secuencias import (
    extraer_secuencia_landmarks,
    secuencia_desde_keypoints,
    detector_para_lote,
    ResultadoSecuencia,
    VERSION_SECUENCIAS,
)
from app.servicios.trazabilidad_entrenamiento import (
    ETIQUETA_TODAS,
    ContadorUnidades,
    ModoEntrenamiento,
    construir_grupos,
    construir_metadatos,
    escribir_metadatos,
    huella_dataset,
    resolver_modo,
    resumen_parametros,
    slug,
)
from app.modelos.entrenamiento import ModeloIA
from app.modelos.modelo_adaptativo import ModeloAdaptativoSenas
from app.modelos.dataset import VideoDataset, CategoriaDataset, EstadoVideo
from app.modelos.categoria import Categoria
from app.utilidades.base_datos import SessionLocal
from app.servicios.config_tipo_senas import (
    detectar_tipo_sena,
    obtener_config_sena,
    validar_consistencia_categoria,
    es_categoria_alfabeto,
    calcular_factor_confusion_mejorado,
    es_confusion_dinamica,
)
from app.utilidades.augmentation_inteligente import (
    crear_sampler_balanceado,
    obtener_parametros_entrenamiento_optimizados,
    validar_configuracion_dataset,
)
from app.utilidades.aumento_keypoints import (
    PROB_TEMPORAL,
    TRANSFORMACIONES_ROBUSTEZ,
    Transformacion,
    aplicar_aumento,
    aplicar_transformacion,
    deformar_tiempo,
    descripcion_aumento,
)
from app.utilidades.normalizar_manos import normalizar_para_sena
from app.servicios.detector_confusiones import UMBRAL_CONFUSION_DEFECTO, detectar_confusiones_desde_meta
from app.servicios.umbral_clase import calcular_umbral_por_clase

logger = logging.getLogger(__name__)

progresos_entrenamiento: Dict[str, Any] = {}
_lock_progresos = Lock()

SEED_ENTRENAMIENTO = 42
ROL_BD_ENTRENAMIENTO = "rol_bd_admin"
EPSILON_SCORE = 1e-9
PESO_PENALIZACION_PARES = 0.25
FRACCION_VALIDACION = 0.2
SPLITS_GRUPALES = 5


def _leer_float_env(nombre: str, defecto: float) -> float:
    try:
        return float(os.getenv(nombre, defecto))
    except (TypeError, ValueError):
        return defecto


FRACCION_TEST_INTERNA = min(0.3, max(0.0, _leer_float_env("FRACCION_TEST_INTERNA", 0.1)))
UMBRAL_MIN_SIN_TEST_INDEPENDIENTE = min(0.9, max(0.0, _leer_float_env("UMBRAL_MIN_SIN_TEST", 0.5)))
SESIONES_TEST = {t.strip().lower() for t in os.getenv("SESIONES_TEST", "").split(",") if t.strip()}

PATRON_LOTE = re.compile(r"_L([0-9a-z]{6,})_\d+", re.IGNORECASE)


def _lote_desde_ruta(ruta_video: Optional[str]) -> Optional[str]:
    if not ruta_video:
        return None
    coincidencia = PATRON_LOTE.search(os.path.basename(str(ruta_video)))
    return coincidencia.group(1).lower() if coincidencia else None


def _cargar_overrides_tipo() -> Dict[str, str]:
    raw = os.getenv("TYPE_OVERRIDES", "").strip()
    overrides: Dict[str, str] = {}
    for trozo in raw.split(";"):
        if "=" in trozo:
            nombre, tipo = trozo.split("=", 1)
            nombre = nombre.strip().upper()
            tipo = tipo.strip().upper()
            if nombre and tipo in {"ESTATICA", "DINAMICA"}:
                overrides[nombre] = tipo
    return overrides


TYPE_OVERRIDES = _cargar_overrides_tipo()


def _tipo_efectivo(nombre: str) -> str:
    override = TYPE_OVERRIDES.get(nombre.upper())
    if override:
        return override
    return detectar_tipo_sena(nombre)


def _asumir_rol_entrenamiento(db: Session) -> None:
    db.execute(text(f"SET LOCAL ROLE {ROL_BD_ENTRENAMIENTO}"))


@contextmanager
def _sesion_entrenamiento():
    db = SessionLocal()
    try:
        _asumir_rol_entrenamiento(db)
        yield db
    finally:
        db.close()


def _fijar_semillas(seed: int = SEED_ENTRENAMIENTO) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


class DatasetKeypointsAdaptativo(Dataset):

    def __init__(self, secuencias: List[np.ndarray], labels: List[int], senas: List[str],
                 num_frames: int = 20, es_entrenamiento: bool = True,
                 transformacion_fija: Optional[Transformacion] = None,
                 seed: int = SEED_ENTRENAMIENTO):
        if not (len(secuencias) == len(labels) == len(senas)):
            raise ValueError("secuencias, labels y senas deben tener el mismo tamaño")

        self.secuencias = secuencias
        self.labels = labels
        self.senas = senas
        self.num_frames = num_frames
        self.es_entrenamiento = es_entrenamiento
        self.transformacion_fija = transformacion_fija
        self.rng = np.random.default_rng(seed)
        self.tipos = [_tipo_efectivo(s) for s in senas]
        self.configs = [obtener_config_sena(s) for s in senas]

    def __len__(self):
        return len(self.secuencias)

    def __getitem__(self, idx):
        label = self.labels[idx]
        tipo = self.tipos[idx]
        config = self.configs[idx]

        try:
            secuencia = self.secuencias[idx].copy()

            if secuencia.shape[0] != self.num_frames:
                if secuencia.shape[0] < self.num_frames:
                    ultimo = secuencia[-1] if len(secuencia) > 0 else np.zeros(126, dtype=np.float32)
                    relleno = np.tile(ultimo, (self.num_frames - secuencia.shape[0], 1))
                    secuencia = np.vstack([secuencia, relleno])
                else:
                    indices = np.linspace(0, secuencia.shape[0] - 1, self.num_frames).round().astype(int)
                    secuencia = secuencia[indices]

            if self.transformacion_fija is not None:
                secuencia = aplicar_transformacion(secuencia, self.transformacion_fija)
            elif self.es_entrenamiento:
                if tipo == 'DINAMICA' and self.rng.random() < PROB_TEMPORAL:
                    secuencia = deformar_tiempo(secuencia, self.rng)
                secuencia = aplicar_aumento(secuencia, config, self.rng)

            tensor_keypoints = torch.from_numpy(secuencia.copy()).float()
            tensor_label = torch.tensor(label, dtype=torch.long)
            return tensor_keypoints, tensor_label, tipo
        except Exception as e:
            logger.error(f"Error procesando índice {idx}: {e}")
            raise


class PerdidaContrastivaFocal(nn.Module):

    def __init__(self, clases: List[str], alpha: float = 1.0, gamma: float = 1.5,
                 label_smoothing: float = 0.02):
        super().__init__()
        self.clases = clases
        self.alpha = alpha
        self.gamma = gamma
        self.label_smoothing = label_smoothing

        n = len(clases)
        matriz = torch.ones(n, n, dtype=torch.float32)
        for i in range(n):
            for j in range(n):
                if i != j:
                    matriz[i, j] = calcular_factor_confusion_mejorado(clases[i].upper(), clases[j].upper())
        self.register_buffer('matriz_factores', matriz)

    def forward(self, inputs: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        ce_loss = nn.functional.cross_entropy(
            inputs, targets, reduction='none', label_smoothing=self.label_smoothing
        )
        pt = torch.exp(-ce_loss)
        focal_loss = self.alpha * (1 - pt) ** self.gamma * ce_loss

        _, predicted = torch.max(inputs, 1)
        penalizaciones = self.matriz_factores[targets, predicted].to(focal_loss.dtype)

        return (focal_loss * penalizaciones).mean()


class ServicioEntrenamientoUnificado:

    def __init__(self):
        self.modelo_dir = Path('modelos_entrenados')
        self.modelo_dir.mkdir(exist_ok=True)
        self.secuencias_dir = Path("archivos_subidos") / "secuencias_dataset"
        self.secuencias_dir.mkdir(parents=True, exist_ok=True)
        self.device, self.gpu_info = self._detectar_y_configurar_gpu()
        self.batch_size, self.num_frames, self.num_workers = self._configurar_recursos()
        self.weight_decay = 1e-4
        self.min_videos_por_sena = 25
        self.min_accuracy = 0.65
        self.min_accuracy_por_clase = 0.55
        self.frames_estaticos_modelo = 12
        self.learning_rate_base = 0.0008
        self.epochs_base = 250

        self.redis_client = None
        redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0")
        try:
            self.redis_client = redis.from_url(redis_url, decode_responses=True)
            self.redis_client.ping()
            logger.info("Conexión a Redis exitosa para progresos compartidos.")
        except Exception as e:
            logger.warning(f"No se pudo conectar a Redis ({redis_url}): {e}. Se usará memoria local.")
            self.redis_client = None

        logger.info(f"Servicio optimizado para 50 videos/clase: batch_size={self.batch_size}, min_sena_videos={self.min_videos_por_sena}, epochs={self.epochs_base}")

    def _configurar_recursos(self) -> Tuple[int, int, int]:
        import platform
        num_workers = 0 if platform.system() == 'Windows' else 2
        if not torch.cuda.is_available():
            return 8, 20, 0
        memoria_gpu = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        if memoria_gpu >= 8:
            return 8, 20, num_workers
        return 6, 20, num_workers

    def _detectar_y_configurar_gpu(self) -> Tuple[torch.device, Optional[Dict[str, Any]]]:
        if not torch.cuda.is_available():
            logger.info("GPU no disponible, usando CPU")
            return torch.device('cpu'), None

        torch.cuda.set_device(0)
        device = torch.device('cuda:0')
        nombre = torch.cuda.get_device_name(0)
        memoria_total = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)

        torch.cuda.empty_cache()
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.enabled = True

        logger.info(f"GPU detectada: {nombre} - {memoria_total:.2f} GB")
        return device, {"nombre": nombre, "memoria_total_gb": round(memoria_total, 2)}

    def generar_nombre_modelo(self, etiqueta: str = ETIQUETA_TODAS) -> str:
        return f"modelo_{slug(etiqueta)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    @staticmethod
    def _tasa_confusion_pares(matriz: np.ndarray, pares: List[Tuple[int, int]]) -> float:
        if not pares:
            return 0.0
        confundidos = sum(int(matriz[i][j]) for i, j in pares)
        reales = sum(int(matriz[i].sum()) for i in {i for i, _ in pares})
        return confundidos / reales if reales > 0 else 0.0

    def _obtener_videos_utilizables(self, categoria_ids: List[int], db: Session) -> List[Dict[str, Any]]:
        filas = db.query(
            VideoDataset.id, VideoDataset.sena,
            VideoDataset.ruta_video, VideoDataset.drive_file_id,
        ).filter(
            VideoDataset.estado == EstadoVideo.APROBADO,
            VideoDataset.categoria_id.in_(categoria_ids)
        ).all()

        return [{"id": int(f.id), "sena": f.sena or "sin_clasificar",
                 "ruta_video": f.ruta_video, "drive_file_id": f.drive_file_id} for f in filas]

    def _mapa_lotes_por_video(self, categoria_ids: List[int]) -> Dict[int, str]:
        with _sesion_entrenamiento() as db:
            videos = self._obtener_videos_utilizables(categoria_ids, db)

        mapa: Dict[int, str] = {}
        for v in videos:
            lote = _lote_desde_ruta(v["ruta_video"])
            if lote:
                mapa[v["id"]] = lote
        return mapa

    def _dividir_train_val(self, labels: List[int], grupos: List[str]) -> Tuple[np.ndarray, np.ndarray, str]:
        total = len(labels)
        indices = np.arange(total)
        hay_grupos_compartidos = len(set(grupos)) < total

        if hay_grupos_compartidos:
            try:
                sgkf = StratifiedGroupKFold(
                    n_splits=SPLITS_GRUPALES, shuffle=True, random_state=SEED_ENTRENAMIENTO
                )
                train_idx, val_idx = next(sgkf.split(indices, labels, groups=np.array(grupos)))
                clases_total = set(labels)
                if (set(labels[i] for i in train_idx) == clases_total
                        and set(labels[i] for i in val_idx) == clases_total):
                    return train_idx, val_idx, "StratifiedGroupKFold"
                logger.warning("El split agrupado por lote no cubre todas las clases; "
                               "se usa StratifiedShuffleSplit")
            except Exception as e:
                logger.warning(f"No se pudo hacer el split agrupado por lote: {e}. "
                               f"Se usa StratifiedShuffleSplit")

        sss = StratifiedShuffleSplit(n_splits=1, test_size=FRACCION_VALIDACION, random_state=42)
        train_idx, val_idx = next(sss.split(indices, labels))
        return train_idx, val_idx, "StratifiedShuffleSplit"

    def _separar_test(self, labels: List[int], lotes: List[Optional[str]]
                      ) -> Tuple[np.ndarray, np.ndarray, str]:
        total = len(labels)
        indices = np.arange(total)

        if SESIONES_TEST:
            externos = np.array([i for i in range(total) if lotes[i] in SESIONES_TEST], dtype=int)
            if len(externos) > 0:
                resto = np.array([i for i in range(total) if lotes[i] not in SESIONES_TEST], dtype=int)
                return resto, externos, "sesion_externa"
            logger.warning(f"SESIONES_TEST={sorted(SESIONES_TEST)} no coincide con ningún video; "
                           f"se usa el test interno")

        if FRACCION_TEST_INTERNA > 0:
            try:
                sss = StratifiedShuffleSplit(
                    n_splits=1, test_size=FRACCION_TEST_INTERNA, random_state=SEED_ENTRENAMIENTO + 1
                )
                resto, test = next(sss.split(indices, labels))
                return resto, test, "interno_misma_sesion"
            except Exception as e:
                logger.warning(f"No se pudo separar el test interno: {e}")

        return indices, np.array([], dtype=int), "ninguno"

    def _evaluar_conjunto(self, model, secuencias: List[np.ndarray], labels: List[int],
                          senas: List[str], clases: List[str], batch_size: int,
                          usa_amp: bool) -> Dict[str, Any]:
        n = len(clases)
        matriz = np.zeros((n, n), dtype=int)
        if not secuencias:
            return {"muestras": 0, "accuracy": None, "accuracy_por_clase": {},
                    "matriz_confusion": matriz.tolist()}

        dataset = DatasetKeypointsAdaptativo(secuencias, labels, senas, self.num_frames, False)
        loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, num_workers=0)
        model.eval()

        with torch.no_grad():
            for keypoints, labels_batch, tipos_batch in loader:
                keypoints = keypoints.to(self.device, non_blocking=True)
                if usa_amp:
                    with torch.cuda.amp.autocast():
                        outputs = model.forward_batch_mixto(keypoints, tipos_batch)
                else:
                    outputs = model.forward_batch_mixto(keypoints, tipos_batch)
                for real, pred in zip(labels_batch.tolist(), outputs.argmax(dim=1).tolist()):
                    matriz[real][pred] += 1

        total = int(matriz.sum())
        por_clase: Dict[str, float] = {}
        for i, clase in enumerate(clases):
            total_clase = int(matriz[i].sum())
            if total_clase > 0:
                por_clase[clase] = float(matriz[i][i] / total_clase)

        return {
            "muestras": total,
            "accuracy": float(np.trace(matriz) / total) if total > 0 else None,
            "accuracy_por_clase": por_clase,
            "matriz_confusion": matriz.tolist(),
        }

    def _cargar_videos_orm(self, ids: List[int]) -> List[VideoDataset]:
        if not ids:
            return []
        with _sesion_entrenamiento() as db:
            videos = db.query(VideoDataset).filter(VideoDataset.id.in_(ids)).all()
            db.expunge_all()
            return videos

    def _nombres_categorias(self, categoria_ids: List[int]) -> Dict[int, str]:
        with _sesion_entrenamiento() as db:
            filas = db.query(CategoriaDataset.id, CategoriaDataset.nombre).filter(
                CategoriaDataset.id.in_(categoria_ids)
            ).all()
        return {int(f.id): f.nombre for f in filas}

    def _calcular_clases_por_categoria(self, ids_list: List[int]) -> Dict[str, List[str]]:
        if not ids_list:
            return {}
        with _sesion_entrenamiento() as db:
            filas = db.query(VideoDataset.categoria_id, VideoDataset.sena).filter(
                VideoDataset.id.in_(ids_list),
                VideoDataset.estado == EstadoVideo.APROBADO
            ).all()
        por_cat: Dict[str, set] = {}
        for cat_id, sena in filas:
            if cat_id is None or not sena:
                continue
            por_cat.setdefault(str(cat_id), set()).add(str(sena).upper())
        return {k: sorted(v) for k, v in por_cat.items()}

    def validar_dataset_entrenamiento(self, categoria_ids: List[int], db: Session) -> Dict[str, Any]:
        try:
            videos_db = self._obtener_videos_utilizables(categoria_ids, db)

            videos_validos, videos_no_encontrados = [], []
            for video in videos_db:
                tiene_local = bool(video["ruta_video"] and os.path.exists(video["ruta_video"]))
                tiene_drive = bool(video["drive_file_id"])
                tiene_kp_cliente = self._cargar_keypoints_cliente(video["id"]) is not None
                tiene_secuencia = (self.secuencias_dir / f"{video['id']}.npz").exists()
                if tiene_local or tiene_drive or tiene_kp_cliente or tiene_secuencia:
                    videos_validos.append(video)
                else:
                    videos_no_encontrados.append(video)

            videos_por_sena: Dict[str, List] = {}
            for video in videos_validos:
                videos_por_sena.setdefault(video["sena"], []).append(video)

            senas_con_minimo = [s for s, v in videos_por_sena.items() if len(v) >= self.min_videos_por_sena]
            senas_sin_minimo = [s for s in videos_por_sena if s not in senas_con_minimo]
            senas_estaticas = [s for s in videos_por_sena if _tipo_efectivo(s) == 'ESTATICA']
            senas_dinamicas = [s for s in videos_por_sena if s not in senas_estaticas]

            consistencia = validar_consistencia_categoria(list(videos_por_sena.keys()))
            es_alfabeto = es_categoria_alfabeto(list(videos_por_sena.keys()))
            total_videos = len(videos_validos)

            valido = (
                total_videos >= 40 and
                len(senas_con_minimo) >= 2 and
                len(senas_sin_minimo) == 0
            )

            return {
                "valido": valido, "total_videos": total_videos,
                "videos_validos": len(videos_validos),
                "videos_no_encontrados": len(videos_no_encontrados),
                "total_senas": len(videos_por_sena),
                "senas_con_minimo": senas_con_minimo,
                "senas_sin_minimo": senas_sin_minimo,
                "senas_estaticas": senas_estaticas,
                "senas_dinamicas": senas_dinamicas,
                "distribucion": {"estaticas": len(senas_estaticas), "dinamicas": len(senas_dinamicas),
                                 "tipo_predominante": consistencia.get('tipo_mayoritario')},
                "consistencia": consistencia, "es_categoria_alfabeto": es_alfabeto,
                "minimo_videos_requerido": 40, "minimo_senas_requerido": 2,
                "minimo_videos_por_sena": self.min_videos_por_sena,
                "cumple_requisitos": {
                    "videos_totales": total_videos >= 40,
                    "senas_suficientes": len(senas_con_minimo) >= 2,
                    "videos_por_sena": len(senas_sin_minimo) == 0
                }
            }
        except Exception as e:
            logger.error(f"Error validando dataset: {e}")
            return {"valido": False, "error": str(e), "total_videos": 0, "videos_validos": 0,
                    "total_senas": 0, "senas_con_minimo": [], "senas_sin_minimo": []}

    def _progreso_por_defecto(self, nombre_modelo: str, estado: str, mensaje: str, entrenando: bool) -> Dict[str, Any]:
        return {
            "nombre_modelo": nombre_modelo, "estado": estado, "progreso": 0.0,
            "epoch_actual": 0, "total_epochs": 0, "accuracy": 0.0, "loss": 0.0,
            "train_loss": 0.0, "train_accuracy": 0.0, "num_clases": 0, "clases": [],
            "total_videos": 0, "frames_procesados": 0, "total_frames": 0,
            "mensaje": mensaje, "entrenando": entrenando, "advertencias_dataset": [],
            "accuracy_por_clase": {}, "regresiones": []
        }

    def obtener_progreso_entrenamiento(self, nombre_modelo: str) -> Dict[str, Any]:
        if self.redis_client:
            try:
                datos = self.redis_client.get(f"progreso:{nombre_modelo}")
                if datos:
                    return json.loads(datos)
            except Exception as e:
                logger.error(f"Error leyendo de Redis: {e}")

        with _lock_progresos:
            if nombre_modelo in progresos_entrenamiento:
                p = progresos_entrenamiento[nombre_modelo]
                return {
                    "nombre_modelo": p.get("nombre_modelo", nombre_modelo),
                    "estado": p.get("estado", "desconocido"),
                    "progreso": p.get("progreso", 0.0),
                    "epoch_actual": p.get("epoch_actual", 0),
                    "total_epochs": p.get("total_epochs", 0),
                    "accuracy": p.get("accuracy", 0.0),
                    "loss": p.get("loss", 0.0),
                    "train_loss": p.get("train_loss", 0.0),
                    "train_accuracy": p.get("train_accuracy", 0.0),
                    "num_clases": p.get("num_clases", 0),
                    "clases": p.get("clases", []),
                    "total_videos": p.get("total_videos", 0),
                    "frames_procesados": p.get("frames_procesados", 0),
                    "total_frames": p.get("total_frames", 0),
                    "mensaje": p.get("mensaje", ""),
                    "fecha_inicio": p.get("fecha_inicio", datetime.now().isoformat()),
                    "entrenando": p.get("entrenando", False),
                    "accuracy_por_clase": p.get("accuracy_por_clase", {}),
                    "advertencias_dataset": p.get("advertencias_dataset", []),
                    "regresiones": p.get("regresiones", [])
                }

        try:
            from app.modelos.version_modelo import VersionModelo
            import re as _re

            with _sesion_entrenamiento() as db:
                modelo_db = db.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()
                if not modelo_db:
                    return self._progreso_por_defecto(nombre_modelo, "preparando", "Inicializando entrenamiento...", True)

                clases = json.loads(modelo_db.clases_json) if modelo_db.clases_json else []

                version = db.query(VersionModelo).filter(
                    VersionModelo.modelo_id == modelo_db.id
                ).order_by(VersionModelo.fecha.desc()).first()

                estado = "completado" if modelo_db.activo else "inactivo"
                regresiones = []

                if not modelo_db.activo and version and version.motivo_inactividad:
                    if version.motivo_inactividad.startswith("Rechazada por regresión"):
                        estado = "completado_con_regresion"
                        matches = _re.findall(r'([A-Za-z0-9]+) ([+-]\d+\.\d+)%', version.motivo_inactividad)
                        for clase, delta_str in matches:
                            regresiones.append({
                                "clase": clase,
                                "delta": float(delta_str) / 100.0
                            })
                        if not regresiones:
                            regresiones = [{"clase": "Desconocida", "delta": -1.0}]

                return {
                    "nombre_modelo": modelo_db.nombre,
                    "estado": estado,
                    "progreso": 100.0 if modelo_db.activo or estado == "completado_con_regresion" else 0.0,
                    "epoch_actual": modelo_db.epocas_entrenamiento or 0,
                    "total_epochs": modelo_db.epocas_entrenamiento or 0,
                    "accuracy": float(modelo_db.accuracy) if modelo_db.accuracy else 0.0,
                    "loss": 0.0, "train_loss": 0.0, "train_accuracy": 0.0,
                    "num_clases": modelo_db.num_clases or 0,
                    "clases": clases,
                    "total_videos": modelo_db.total_imagenes or 0,
                    "frames_procesados": (modelo_db.total_imagenes or 0) * self.num_frames,
                    "total_frames": (modelo_db.total_imagenes or 0) * self.num_frames,
                    "fecha_entrenamiento": modelo_db.fecha_entrenamiento.isoformat() if modelo_db.fecha_entrenamiento else None,
                    "mensaje": version.motivo_inactividad if estado == "completado_con_regresion" else ("Modelo completado previamente" if modelo_db.activo else "Modelo inactivo"),
                    "entrenando": False,
                    "accuracy_por_clase": version.accuracy_por_clase if version else {},
                    "regresiones": regresiones
                }
        except Exception as e:
            logger.error(f"Error consultando progreso en BD: {e}")
            return self._progreso_por_defecto(nombre_modelo, "error", f"Error consultando: {e}", False)

    def _actualizar_progreso(self, nombre_modelo: str, **campos):
        with _lock_progresos:
            if nombre_modelo in progresos_entrenamiento:
                progresos_entrenamiento[nombre_modelo].update(campos)
                if self.redis_client:
                    try:
                        self.redis_client.set(
                            f"progreso:{nombre_modelo}",
                            json.dumps(progresos_entrenamiento[nombre_modelo]),
                            ex=86400
                        )
                    except Exception as e:
                        logger.error(f"Error escribiendo en Redis: {e}")

    def _ajustar_longitud(self, secuencia: np.ndarray) -> np.ndarray:
        if secuencia.shape[0] == self.num_frames:
            return secuencia
        indices = np.linspace(0, secuencia.shape[0] - 1, self.num_frames).round().astype(int)
        return secuencia[indices]

    def _leer_secuencia_guardada(self, video_id: int, sena: Optional[str] = None) -> Tuple[bool, Optional[np.ndarray]]:
        ruta = self.secuencias_dir / f"{video_id}.npz"
        if not ruta.exists():
            return False, None
        try:
            with np.load(ruta) as datos:
                secuencia = datos["secuencia"]
                estado = datos["estado"]
                version = int(datos["version"]) if "version" in datos else 0
        except Exception as e:
            logger.warning(f"Secuencia ilegible {ruta.name}: {e}")
            return False, None

        if version != VERSION_SECUENCIAS:
            return False, None
        if secuencia.ndim != 2 or secuencia.shape[1] != 126 or secuencia.shape[0] == 0:
            return False, None
        if not (estado > 0).any():
            return True, None
        return True, self._ajustar_longitud(
            normalizar_para_sena(secuencia.astype(np.float32), sena)
        )

    def _guardar_secuencia(self, video_id: int, resultado: ResultadoSecuencia) -> None:
        try:
            np.savez_compressed(
                self.secuencias_dir / f"{video_id}.npz",
                secuencia=resultado.secuencia, estado=resultado.estado,
                version=np.array(VERSION_SECUENCIAS),
            )
        except Exception as e:
            logger.warning(f"No se pudo guardar secuencia {video_id}: {e}")

    def _cargar_keypoints_cliente(self, video_id: int) -> Optional[list]:
        ruta = self.secuencias_dir / f"{video_id}_kp_cliente.npz"
        if not ruta.exists():
            return None
        try:
            with np.load(ruta) as datos:
                return list(datos["keypoints"])
        except Exception as e:
            logger.warning(f"No se pudo leer kp cliente {video_id}: {e}")
            return None

    def _cargar_copias_aumentadas(
        self, ids: List[int], senas_por_id: Optional[Dict[int, str]] = None
    ) -> Dict[int, List[np.ndarray]]:
        if os.getenv("USAR_COPIAS_AUMENTADAS", "1") != "1":
            return {}

        resultado: Dict[int, List[np.ndarray]] = {}
        for video_id in set(ids):
            for ruta in sorted(self.secuencias_dir.glob(f"{video_id}_aug*.npz")):
                try:
                    with np.load(ruta) as datos:
                        version = int(datos["version"]) if "version" in datos else 0
                        secuencia = datos["secuencia"]
                        estado = datos["estado"]
                except Exception as e:
                    logger.warning(f"Copia aumentada ilegible {ruta.name}: {e}")
                    continue

                if version != VERSION_SECUENCIAS:
                    continue
                if secuencia.ndim != 2 or secuencia.shape[1] != 126 or secuencia.shape[0] == 0:
                    continue
                if not (estado > 0).any():
                    continue

                sena_copia = (senas_por_id or {}).get(video_id)
                resultado.setdefault(video_id, []).append(
                    self._ajustar_longitud(
                        normalizar_para_sena(secuencia.astype(np.float32), sena_copia)
                    )
                )
        return resultado

    def _preparar_secuencias(self, categoria_ids: List[int], nombre_modelo: str
                             ) -> Tuple[List[np.ndarray], List[str], List[int]]:
        with _sesion_entrenamiento() as db:
            videos = self._obtener_videos_utilizables(categoria_ids, db)

        logger.info(f"Videos aprobados a procesar: {len(videos)}")

        secuencias: List[np.ndarray] = []
        senas: List[str] = []
        ids: List[int] = []
        pendientes: List[Dict[str, Any]] = []

        for v in videos:
            existe, secuencia = self._leer_secuencia_guardada(v["id"], v["sena"])
            if existe:
                if secuencia is not None:
                    secuencias.append(secuencia)
                    senas.append(v["sena"])
                    ids.append(v["id"])
                continue
            pendientes.append(v)

        logger.info(f"Secuencias en disco: {len(secuencias)} | por generar: {len(pendientes)}")

        if not pendientes:
            return secuencias, senas, ids

        videos_por_sena = {}
        for v in videos:
            videos_por_sena[v["sena"]] = videos_por_sena.get(v["sena"], 0) + 1

        senas_validas = [s for s, count in videos_por_sena.items() if count >= self.min_videos_por_sena]
        if len(senas_validas) < 2:
            logger.warning(f"Advertencia: Solo {len(senas_validas)} señas cumplen mínimo ({self.min_videos_por_sena} videos/clase)")
            logger.warning(f"Distribución: {videos_por_sena}")

        con_kp_cliente: Dict[int, list] = {}
        sin_kp: List[Dict[str, Any]] = []
        for v in pendientes:
            kp = self._cargar_keypoints_cliente(v["id"])
            if kp is not None:
                con_kp_cliente[v["id"]] = kp
            else:
                sin_kp.append(v)

        locales = {v["id"]: v["ruta_video"] for v in sin_kp
                   if v["ruta_video"] and os.path.exists(v["ruta_video"])}
        ids_sin_kp = {v["id"] for v in sin_kp}
        solo_drive = [v for v in videos if v["id"] in ids_sin_kp
                      and v["id"] not in locales and v["drive_file_id"]]

        rutas_temporales: Dict[int, str] = {}
        if solo_drive:
            self._actualizar_progreso(nombre_modelo, mensaje=f"Descargando {len(solo_drive)} videos desde Drive...")
            videos_drive = self._cargar_videos_orm([v["id"] for v in solo_drive])
            rutas_temporales = descargar_videos_temporalmente(videos_drive, carpeta_temporal=f"temp_entrenamiento_{nombre_modelo}")

        omitidos_sin_fuente: List[int] = []

        with ExitStack() as pila:
            hands = None

            for i, v in enumerate(pendientes):
                video_id = v["id"]
                sena = v["sena"]
                self._actualizar_progreso(nombre_modelo, mensaje=f"Extrayendo secuencias {i + 1}/{len(pendientes)}...")

                if video_id in con_kp_cliente:
                    arrs = [np.asarray(k, dtype=np.float32) for k in con_kp_cliente[video_id]]
                    resultado = secuencia_desde_keypoints(arrs, self.num_frames)
                else:
                    ruta = locales.get(video_id) or rutas_temporales.get(video_id)
                    if not ruta:
                        omitidos_sin_fuente.append(video_id)
                        continue
                    if hands is None:
                        hands = pila.enter_context(detector_para_lote())
                    resultado = extraer_secuencia_landmarks(ruta, self.num_frames, hands=hands)
                    if resultado is None:
                        logger.warning(f"Video {video_id} ilegible, se omite")
                        continue

                self._guardar_secuencia(video_id, resultado)

                if (resultado.estado > 0).any():
                    secuencias.append(
                        normalizar_para_sena(resultado.secuencia, sena)
                    )
                    senas.append(sena)
                    ids.append(video_id)

        if omitidos_sin_fuente:
            logger.warning(
                f"{len(omitidos_sin_fuente)} videos no se pudieron regenerar (sin video local, sin Drive "
                f"y sin keypoints de cliente) y quedan fuera del entrenamiento: {omitidos_sin_fuente[:20]}"
            )

        if len(secuencias) < 20:
            raise Exception(f"Insuficientes videos: {len(secuencias)} (mínimo 20)")

        logger.info(f"Dataset preparado: {len(secuencias)} secuencias, {len(set(senas))} señas únicas")
        return secuencias, senas, ids

    def _evaluar_robustez(self, model, val_secuencias: List[np.ndarray], val_labels: List[int],
                          val_senas: List[str], batch_size: int, usa_amp: bool) -> Dict[str, float]:
        resultados: Dict[str, float] = {}
        try:
            model.eval()
            for nombre, transformacion in TRANSFORMACIONES_ROBUSTEZ.items():
                dataset = DatasetKeypointsAdaptativo(
                    val_secuencias, val_labels, val_senas, self.num_frames, False,
                    transformacion_fija=transformacion,
                )
                loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, num_workers=0)
                aciertos = total = 0

                with torch.no_grad():
                    for keypoints, labels_batch, tipos_batch in loader:
                        keypoints = keypoints.to(self.device, non_blocking=True)
                        labels_batch = labels_batch.to(self.device, non_blocking=True)

                        if usa_amp:
                            with torch.cuda.amp.autocast():
                                outputs = model.forward_batch_mixto(keypoints, tipos_batch)
                        else:
                            outputs = model.forward_batch_mixto(keypoints, tipos_batch)

                        aciertos += (outputs.argmax(dim=1) == labels_batch).sum().item()
                        total += labels_batch.size(0)

                resultados[nombre] = float(aciertos / total) if total > 0 else 0.0
        except Exception as e:
            logger.warning(f"No se pudo evaluar la robustez del modelo: {e}")
            return {}

        return resultados

    def entrenar(self, nombre_modelo: str, categoria_ids: List[int], epochs: int,
                 desactivar_otros: bool = True,
                 etiqueta_categoria: str = ETIQUETA_TODAS,
                 modo: str = ModoEntrenamiento.MODELO_UNICO.value,
                 vincular_categorias: bool = False) -> bool:
        _fijar_semillas()

        model = train_loader = val_loader = None
        try:
            with _lock_progresos:
                if nombre_modelo not in progresos_entrenamiento:
                    progresos_entrenamiento[nombre_modelo] = {
                        **self._progreso_por_defecto(nombre_modelo, "iniciando", "Inicializando entrenamiento...", True),
                        "total_epochs": epochs,
                        "fecha_inicio": datetime.now().isoformat()
                    }
                else:
                    progresos_entrenamiento[nombre_modelo].update({
                        "estado": "iniciando",
                        "entrenando": True,
                        "mensaje": "Inicializando entrenamiento...",
                        "total_epochs": epochs
                    })
                if self.redis_client:
                    try:
                        self.redis_client.set(
                            f"progreso:{nombre_modelo}",
                            json.dumps(progresos_entrenamiento[nombre_modelo]),
                            ex=86400
                        )
                    except Exception:
                        pass

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                gc.collect()

            secuencias_todas, senas_todas, ids_todos = self._preparar_secuencias(categoria_ids, nombre_modelo)

            self._actualizar_progreso(nombre_modelo, estado="preparando_datos",
                                       mensaje="Preparando dataset...", total_videos=len(secuencias_todas))

            indices_por_sena: Dict[str, List[int]] = {}
            for i, sena in enumerate(senas_todas):
                indices_por_sena.setdefault(sena, []).append(i)

            senas_validas = {k: v for k, v in indices_por_sena.items() if len(v) >= self.min_videos_por_sena}
            if len(senas_validas) < 2:
                raise Exception(f"Se necesitan al menos 2 señas con {self.min_videos_por_sena}+ videos. "
                                f"Señas válidas: {list(senas_validas.keys())}")

            senas_descartadas = {k: len(v) for k, v in indices_por_sena.items() if k not in senas_validas}

            clases = sorted(senas_validas.keys())
            clase_a_idx = {clase: i for i, clase in enumerate(clases)}
            tipos_senas = {clase: _tipo_efectivo(clase) for clase in clases}

            for clase, tipo in tipos_senas.items():
                if clase.upper() in TYPE_OVERRIDES:
                    logger.info(f"[TYPE_OVERRIDE] '{clase}' forzada a {tipo} (era {detectar_tipo_sena(clase)})")

            pares_dinamicos = [
                (i, j) for i in range(len(clases)) for j in range(len(clases))
                if i != j and es_confusion_dinamica(clases[i], clases[j])
            ]
            if pares_dinamicos:
                nombres_pares = sorted({tuple(sorted((clases[i], clases[j]))) for i, j in pares_dinamicos})
                logger.info(f"Pares dinámicos confusos en este entrenamiento: {nombres_pares}")

            videos_por_clase = {clase: len(indices) for clase, indices in senas_validas.items()}
            validacion = validar_configuracion_dataset(clases, videos_por_clase)
            if validacion['advertencias']:
                logger.info(f"Advertencias: {validacion['advertencias']}")

            self._actualizar_progreso(nombre_modelo,
                                       advertencias_dataset=validacion['problemas'] + validacion['advertencias'])

            secuencias, labels, senas_list, ids_list = [], [], [], []
            for clase, indices in senas_validas.items():
                for i in indices:
                    secuencias.append(secuencias_todas[i])
                    labels.append(clase_a_idx[clase])
                    senas_list.append(clase)
                    ids_list.append(ids_todos[i])

            total_videos = len(secuencias)
            total_frames = total_videos * self.num_frames

            parametros = obtener_parametros_entrenamiento_optimizados(clases)

            if not epochs or epochs <= 0:
                epochs = parametros.get('epochs', self.epochs_base)
                logger.info(f"No llegó un número de épocas válido desde la solicitud; "
                            f"se usa el valor calculado automáticamente: {epochs}")
            else:
                epochs = int(epochs)

            epochs = max(5, min(epochs, 500))

            lr = float(parametros.get('learning_rate', self.learning_rate_base))
            patience = int(parametros.get('patience', 40))
            focal_gamma = float(parametros.get('focal_gamma', 1.8))
            label_smoothing = float(parametros.get('label_smoothing', 0.015))

            batch_size_entrenamiento = min(self.batch_size, int(parametros.get('batch_size', self.batch_size)))

            logger.info(f"Hiperparámetros: lr={lr}, epochs={epochs}, patience={patience}, "
                        f"batch_size={batch_size_entrenamiento}, focal_gamma={focal_gamma}, "
                        f"label_smoothing={label_smoothing}")

            self._actualizar_progreso(
                nombre_modelo, num_clases=len(clases), clases=clases,
                total_videos=total_videos, total_frames=total_frames,
                total_epochs=epochs,
                estado="cargando_datos", mensaje=f"Preparando {total_videos} secuencias..."
            )

            lotes_por_video = self._mapa_lotes_por_video(categoria_ids)
            lotes_lista = [lotes_por_video.get(vid) for vid in ids_list]
            grupos_split = [lotes_por_video.get(vid, f"video_{vid}") for vid in ids_list]
            lotes_detectados = len({lote for lote in lotes_lista if lote})

            resto_idx, test_idx, tipo_test = self._separar_test(labels, lotes_lista)
            test_independiente = tipo_test == "sesion_externa"

            train_rel, val_rel, tipo_split = self._dividir_train_val(
                [labels[i] for i in resto_idx], [grupos_split[i] for i in resto_idx]
            )
            train_idx = resto_idx[train_rel]
            val_idx = resto_idx[val_rel]
            logger.info(f"Split train/val: {tipo_split} | train={len(train_idx)} val={len(val_idx)} "
                        f"test={len(test_idx)} ({tipo_test}) | lotes de captura detectados: {lotes_detectados}")
            if not test_independiente:
                logger.warning("El test NO es independiente de la sesión de entrenamiento: define "
                               "SESIONES_TEST con el id de lote de una sesión grabada aparte para "
                               "medir generalización real")

            train_secuencias = [secuencias[i] for i in train_idx]
            val_secuencias = [secuencias[i] for i in val_idx]
            train_labels = [labels[i] for i in train_idx]
            val_labels = [labels[i] for i in val_idx]
            train_senas = [senas_list[i] for i in train_idx]
            val_senas = [senas_list[i] for i in val_idx]
            test_secuencias = [secuencias[i] for i in test_idx]
            test_labels = [labels[i] for i in test_idx]
            test_senas = [senas_list[i] for i in test_idx]

            copias_aug = self._cargar_copias_aumentadas(
                [ids_list[i] for i in train_idx],
                {ids_list[i]: senas_list[i] for i in train_idx},
            )
            copias_train = 0
            for i in train_idx:
                for secuencia_aug in copias_aug.get(ids_list[i], []):
                    train_secuencias.append(secuencia_aug)
                    train_labels.append(labels[i])
                    train_senas.append(senas_list[i])
                    copias_train += 1
            if copias_train:
                logger.info(f"Copias aumentadas añadidas solo al entrenamiento: {copias_train}")

            sampler = crear_sampler_balanceado(train_labels, train_senas, clases)

            train_dataset = DatasetKeypointsAdaptativo(train_secuencias, train_labels, train_senas, self.num_frames, True)
            val_dataset = DatasetKeypointsAdaptativo(val_secuencias, val_labels, val_senas, self.num_frames, False)

            train_loader = DataLoader(train_dataset, batch_size=batch_size_entrenamiento, sampler=sampler,
                                       num_workers=0, drop_last=True)
            val_loader = DataLoader(val_dataset, batch_size=batch_size_entrenamiento, shuffle=False,
                                     num_workers=0, drop_last=False)

            self._actualizar_progreso(nombre_modelo, estado="creando_modelo", mensaje="Inicializando modelo...")

            model = ModeloAdaptativoSenas(len(clases), tipos_senas, self.frames_estaticos_modelo).to(self.device)
            parametros_modelo = resumen_parametros(model, tipos_senas)
            logger.info(f"Modelo con {parametros_modelo['totales']:,} parámetros totales "
                        f"({parametros_modelo['entrenables']:,} entrenables, "
                        f"{parametros_modelo['entrenables_con_gradiente_en_este_modelo']:,} con gradiente en este modelo)")

            contador = ContadorUnidades(self.num_frames, self.frames_estaticos_modelo)

            criterion = PerdidaContrastivaFocal(clases, alpha=1.0, gamma=focal_gamma,
                                                 label_smoothing=label_smoothing).to(self.device)
            optimizer = optim.AdamW(model.parameters(), lr=lr, weight_decay=self.weight_decay,
                                     betas=(0.9, 0.999))

            warmup_epochs = max(5, min(20, epochs // 10))
            scheduler = optim.lr_scheduler.OneCycleLR(
                optimizer, max_lr=lr, epochs=epochs, steps_per_epoch=max(1, len(train_loader)),
                pct_start=warmup_epochs / epochs, anneal_strategy='cos'
            )
            scaler = torch.cuda.amp.GradScaler() if torch.cuda.is_available() else None

            self._actualizar_progreso(nombre_modelo, estado="entrenando", mensaje="Entrenamiento en progreso...")

            best_accuracy = 0.0
            mejor_score = -1.0
            mejor_loss = float('inf')
            mejor_epoca = 0
            mejor_tasa_pares = 0.0
            best_model_state = None
            patience_counter = 0
            matriz_confusion_val = np.zeros((len(clases), len(clases)), dtype=int)
            train_acc_mejor = 0.0
            historial_epocas: List[Dict[str, float]] = []

            for epoch in range(epochs):
                model.train()
                train_loss = train_correct = train_total = 0

                for batch_idx, (keypoints, labels_batch, tipos_batch) in enumerate(train_loader):
                    try:
                        keypoints = keypoints.to(self.device, non_blocking=True)
                        labels_batch = labels_batch.to(self.device, non_blocking=True)
                        optimizer.zero_grad(set_to_none=True)

                        if scaler:
                            with torch.cuda.amp.autocast():
                                outputs = model.forward_batch_mixto(keypoints, tipos_batch)
                                loss = criterion(outputs, labels_batch)
                            scaler.scale(loss).backward()
                            scaler.unscale_(optimizer)
                            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                            scaler.step(optimizer)
                            scaler.update()
                        else:
                            outputs = model.forward_batch_mixto(keypoints, tipos_batch)
                            loss = criterion(outputs, labels_batch)
                            loss.backward()
                            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                            optimizer.step()

                        scheduler.step()
                        train_loss += loss.item()
                        _, predicted = torch.max(outputs, 1)
                        train_total += labels_batch.size(0)
                        train_correct += (predicted == labels_batch).sum().item()
                        contador.registrar("train", tipos_batch)

                        frames_procesados = (epoch * len(train_loader) + batch_idx + 1) * batch_size_entrenamiento * self.num_frames
                        self._actualizar_progreso(nombre_modelo, frames_procesados=min(frames_procesados, total_frames))

                        del keypoints, labels_batch, outputs, loss, predicted
                    except RuntimeError as e:
                        if "out of memory" not in str(e):
                            raise
                        if torch.cuda.is_available():
                            torch.cuda.empty_cache()
                        gc.collect()

                model.eval()
                val_loss = val_correct = val_total = 0
                matriz_confusion_epoch = np.zeros((len(clases), len(clases)), dtype=int)

                with torch.no_grad():
                    for keypoints, labels_batch, tipos_batch in val_loader:
                        keypoints = keypoints.to(self.device, non_blocking=True)
                        labels_batch = labels_batch.to(self.device, non_blocking=True)

                        if scaler:
                            with torch.cuda.amp.autocast():
                                outputs = model.forward_batch_mixto(keypoints, tipos_batch)
                                loss = criterion(outputs, labels_batch)
                        else:
                            outputs = model.forward_batch_mixto(keypoints, tipos_batch)
                            loss = criterion(outputs, labels_batch)

                        val_loss += loss.item()
                        _, predicted = torch.max(outputs, 1)
                        val_total += labels_batch.size(0)
                        val_correct += (predicted == labels_batch).sum().item()
                        contador.registrar("val", tipos_batch)

                        for real, pred in zip(labels_batch.tolist(), predicted.tolist()):
                            matriz_confusion_epoch[real][pred] += 1

                train_acc = train_correct / train_total if train_total > 0 else 0
                val_acc = val_correct / val_total if val_total > 0 else 0
                avg_train_loss = train_loss / len(train_loader) if len(train_loader) > 0 else 0
                avg_val_loss = val_loss / len(val_loader) if len(val_loader) > 0 else 0

                accuracy_por_clase_epoch = {}
                for i, clase in enumerate(clases):
                    total_clase_epoch = matriz_confusion_epoch[i].sum()
                    accuracy_por_clase_epoch[clase] = (
                        float(matriz_confusion_epoch[i][i] / total_clase_epoch) if total_clase_epoch > 0 else 0.0
                    )
                min_class_acc = min(accuracy_por_clase_epoch.values()) if accuracy_por_clase_epoch else 0.0

                tasa_pares = self._tasa_confusion_pares(matriz_confusion_epoch, pares_dinamicos)
                score_compuesto = 0.6 * val_acc + 0.4 * min_class_acc - PESO_PENALIZACION_PARES * tasa_pares
                contador.cerrar_epoca(epoch + 1)
                historial_epocas.append({
                    "epoca": epoch + 1,
                    "train_loss": round(float(avg_train_loss), 6),
                    "train_acc": round(float(train_acc), 6),
                    "val_loss": round(float(avg_val_loss), 6),
                    "val_acc": round(float(val_acc), 6),
                })

                mensaje_pares = f" | Confusión pares: {tasa_pares:.4f}" if pares_dinamicos else ""
                self._actualizar_progreso(
                    nombre_modelo, epoch_actual=epoch + 1, accuracy=float(val_acc),
                    loss=float(avg_val_loss), train_accuracy=float(train_acc),
                    train_loss=float(avg_train_loss), progreso=((epoch + 1) / epochs) * 100.0,
                    accuracy_por_clase=accuracy_por_clase_epoch,
                    mensaje=f"Época {epoch + 1}/{epochs} | Train: {train_acc:.4f} | Val: {val_acc:.4f} | "
                            f"Peor clase: {min_class_acc:.4f}{mensaje_pares}"
                )

                mejora_score = score_compuesto > mejor_score + EPSILON_SCORE
                empate_con_menor_loss = (
                    abs(score_compuesto - mejor_score) <= EPSILON_SCORE and avg_val_loss < mejor_loss
                )

                if mejora_score or empate_con_menor_loss:
                    mejor_score = max(mejor_score, score_compuesto)
                    mejor_loss = avg_val_loss
                    mejor_epoca = epoch + 1
                    mejor_tasa_pares = tasa_pares
                    best_accuracy = val_acc
                    train_acc_mejor = float(train_acc)
                    best_model_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
                    matriz_confusion_val = matriz_confusion_epoch.copy()
                    contador.marcar_mejor(epoch + 1)
                    patience_counter = 0
                else:
                    patience_counter += 1

                if (epoch + 1) % 10 == 0 or epoch == 0 or epoch == epochs - 1:
                    logger.info(f"Época {epoch + 1:3d}/{epochs} | Train: {train_acc:.4f} | "
                                f"Val: {val_acc:.4f} | ValLoss: {avg_val_loss:.4f} | Best: {best_accuracy:.4f} "
                                f"(época {mejor_epoca}) | Peor clase: {min_class_acc:.4f}{mensaje_pares}")

                if patience_counter >= patience:
                    logger.info(f"Early stopping en época {epoch + 1} (mejor modelo: época {mejor_epoca})")
                    break

                if (epoch + 1) % 10 == 0:
                    gc.collect()
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()

            logger.info(f"Modelo seleccionado de la época {mejor_epoca} con val_loss={mejor_loss:.4f}")

            if best_accuracy < self.min_accuracy:
                raise Exception(f"Accuracy insuficiente: {best_accuracy * 100:.2f}%")

            if best_model_state is not None:
                model.load_state_dict(best_model_state)

            accuracy_por_clase = {}
            for i, clase in enumerate(clases):
                total_clase = matriz_confusion_val[i].sum()
                aciertos_clase = matriz_confusion_val[i][i]
                accuracy_por_clase[clase] = float(aciertos_clase / total_clase) if total_clase > 0 else 0.0

            logger.info(f"Accuracy por clase: {accuracy_por_clase}")

            robustez_val = self._evaluar_robustez(
                model, val_secuencias, val_labels, val_senas,
                batch_size_entrenamiento, scaler is not None,
            )
            if robustez_val:
                logger.info("Robustez en validación: "
                            + " | ".join(f"{k}={v:.4f}" for k, v in robustez_val.items()))

            resultado_test = self._evaluar_conjunto(
                model, test_secuencias, test_labels, test_senas, clases,
                batch_size_entrenamiento, scaler is not None,
            )
            brecha_train_val = float(train_acc_mejor - best_accuracy)
            if resultado_test["muestras"] > 0:
                logger.info(f"Test ({tipo_test}): accuracy={resultado_test['accuracy']:.4f} "
                            f"sobre {resultado_test['muestras']} secuencias | val={best_accuracy:.4f} "
                            f"| train={train_acc_mejor:.4f}")
                if resultado_test["accuracy"] < best_accuracy - 0.10:
                    logger.warning(f"El test ({resultado_test['accuracy']:.4f}) está muy por debajo del "
                                   f"val ({best_accuracy:.4f}): probable sobreajuste al conjunto de validación")
            else:
                logger.warning("No hay conjunto de test: la accuracy reportada es solo de validación")

            detalle_pares = {
                f"{clases[i]}->{clases[j]}": int(matriz_confusion_val[i][j])
                for i, j in pares_dinamicos if matriz_confusion_val[i][j] > 0
            }
            if pares_dinamicos:
                logger.info(f"Confusión entre pares dinámicos (mejor época): tasa={mejor_tasa_pares:.4f}, detalle={detalle_pares}")

            clases_debiles = {c: a for c, a in accuracy_por_clase.items() if a < self.min_accuracy_por_clase}
            if clases_debiles:
                logger.warning(
                    f"Estas clases quedaron por debajo de {self.min_accuracy_por_clase * 100:.0f}% de accuracy: "
                    f"{clases_debiles}. Revisa la calidad e iluminación de esos videos "
                    f"o agrega más ejemplos de esa seña."
                )

            ruta_modelo = self._guardar_modelo(model, nombre_modelo, clases, best_accuracy, tipos_senas,
                                                accuracy_por_clase, matriz_confusion_val.tolist())

            huella = huella_dataset(zip(ids_list, senas_list), VERSION_SECUENCIAS)

            metadatos = construir_metadatos(
                nombre_modelo=nombre_modelo,
                version_modelo="11.0",
                arquitectura="ModeloAdaptativoSenas_LSTM",
                ruta_checkpoint=ruta_modelo,
                modo=modo,
                etiqueta=etiqueta_categoria,
                categoria_ids=categoria_ids,
                seed=SEED_ENTRENAMIENTO,
                hiperparametros={
                    "learning_rate_max": lr,
                    "epochs_configuradas": epochs,
                    "patience": patience,
                    "batch_size": batch_size_entrenamiento,
                    "focal_gamma": focal_gamma,
                    "label_smoothing": label_smoothing,
                    "weight_decay": self.weight_decay,
                    "optimizador": "AdamW",
                    "scheduler": "OneCycleLR",
                    "warmup_epochs": warmup_epochs,
                    "grad_clip_norm": 1.0,
                    "amp": scaler is not None,
                    "num_frames": self.num_frames,
                    "frames_estaticos": self.frames_estaticos_modelo,
                    "peso_penalizacion_pares": PESO_PENALIZACION_PARES,
                    "aumento": descripcion_aumento(),
                    "muestreo": {
                        "tipo": type(sampler).__name__,
                        "muestras_por_epoca": int(len(sampler)),
                        "con_reemplazo": True,
                    },
                },
                dataset={
                    "version": f"ds-{huella[:12]}",
                    "huella_sha256": huella,
                    "version_extractor": VERSION_SECUENCIAS,
                    "num_videos": total_videos,
                    "copias_aumentadas_train": copias_train,
                    "num_clases": len(clases),
                    "clases": clases,
                    "videos_por_clase": videos_por_clase,
                    "senas_descartadas_por_minimo": senas_descartadas,
                    "min_videos_por_sena": self.min_videos_por_sena,
                    "split": {
                        "tipo": tipo_split,
                        "random_state": 42,
                        "test_size": FRACCION_VALIDACION,
                        "train": int(len(train_idx)),
                        "val": int(len(val_idx)),
                        "test": int(len(test_idx)) if len(test_idx) else None,
                        "tipo_test": tipo_test,
                        "agrupado_por_lote": tipo_split == "StratifiedGroupKFold",
                        "lotes_detectados": lotes_detectados,
                    },
                },
                parametros=parametros_modelo,
                unidades={
                    **contador.resumen(),
                    "secuencias_unicas": {"train": int(len(train_idx)), "val": int(len(val_idx)), "test": int(len(test_idx))},
                },
                resultados={
                    "accuracy_val": float(best_accuracy),
                    "mejor_epoca": mejor_epoca,
                    "val_loss_mejor": float(mejor_loss),
                    "score_compuesto_mejor": float(mejor_score),
                    "accuracy_por_clase": accuracy_por_clase,
                    "matriz_confusion": matriz_confusion_val.tolist(),
                    "peor_clase_accuracy": min(accuracy_por_clase.values()) if accuracy_por_clase else 0.0,
                    "clases_debiles": clases_debiles,
                    "tasa_confusion_pares_dinamicos": float(mejor_tasa_pares),
                    "confusiones_pares_dinamicos": detalle_pares,
                    "robustez_val": robustez_val,
                    "train_accuracy_mejor": float(train_acc_mejor),
                    "brecha_train_val": brecha_train_val,
                    "test": {
                        "tipo": tipo_test,
                        "independiente_de_la_sesion": bool(test_independiente),
                        "muestras": resultado_test["muestras"],
                        "accuracy": resultado_test["accuracy"],
                        "accuracy_por_clase": resultado_test["accuracy_por_clase"],
                        "matriz_confusion": resultado_test["matriz_confusion"],
                    },
                    "historial_epocas": historial_epocas,
                },
                entorno={"torch": torch.__version__, "device": str(self.device), "gpu": self.gpu_info},
            )
            umbral_base = metadatos["resultados"].get("umbral_por_clase") or {}
            if test_independiente and resultado_test["accuracy_por_clase"]:
                umbral_test = calcular_umbral_por_clase(resultado_test["accuracy_por_clase"])
                umbral_final = {
                    c: umbral_test.get(c, max(u, UMBRAL_MIN_SIN_TEST_INDEPENDIENTE))
                    for c, u in umbral_base.items()
                }
                umbral_fuente = "test_externo"
            else:
                umbral_final = {c: max(u, UMBRAL_MIN_SIN_TEST_INDEPENDIENTE) for c, u in umbral_base.items()}
                umbral_fuente = "val_con_minimo_conservador"
            metadatos["resultados"]["umbral_por_clase"] = umbral_final
            metadatos["resultados"]["umbral_fuente"] = umbral_fuente

            ruta_meta = escribir_metadatos(ruta_modelo, metadatos)

            try:
                pares_detectados = detectar_confusiones_desde_meta(metadatos, umbral=UMBRAL_CONFUSION_DEFECTO)
                if pares_detectados:
                    logger.info(f"[AUTO-APRENDIZAJE] Se detectaron {len(pares_detectados)} confusiones candidatas.")
                    pares_dict = [p.a_dict() for p in pares_detectados]

                    categorias_destino = []
                    if etiqueta_categoria != ETIQUETA_TODAS:
                        categorias_destino.append(etiqueta_categoria)
                    else:
                        nombres_cats = self._nombres_categorias(categoria_ids)
                        categorias_destino.extend(nombres_cats.values())

                    from app.servicios.catalogo_categorias import aplicar_pares_auto_detectados
                    from app.utilidades.base_datos import SessionOwner
                    db_cat = SessionOwner()
                    try:
                        for cat_name in categorias_destino:
                            if not cat_name:
                                continue
                            resultado_cat = aplicar_pares_auto_detectados(
                                db_cat, cat_name, pares_dict, modelo_origen=nombre_modelo
                            )
                            logger.info(
                                f"[AUTO-APRENDIZAJE] {cat_name}: aplicados={len(resultado_cat['aplicados'])} "
                                f"omitidos={len(resultado_cat['omitidos'])} motivo={resultado_cat.get('motivo', '-')}"
                            )
                    finally:
                        db_cat.close()
            except Exception as e:
                logger.warning(f"[AUTO-APRENDIZAJE] Falló la actualización automática del catálogo: {e}")

            clases_por_categoria = self._calcular_clases_por_categoria(ids_list)

            db_final = SessionLocal()
            try:
                activado = self._actualizar_bd(
                    db_final, nombre_modelo, str(ruta_modelo), clases,
                    best_accuracy, contador.epocas_ejecutadas, total_videos,
                    desactivar_otros=desactivar_otros,
                    ruta_metadatos=str(ruta_meta),
                    parametros=parametros_modelo["totales"],
                    tamano_mb=metadatos["modelo"]["tamano_mb"],
                    accuracy_por_clase=accuracy_por_clase,
                    clases_por_categoria=clases_por_categoria,
                    categoria_ids=categoria_ids,
                    modo=modo,
                    vincular_categorias=vincular_categorias,
                )
            finally:
                db_final.close()

            if not activado:
                return False

            try:
                from app.servicios.gestor_reconocimiento import limpiar_cache
                limpiar_cache()
            except Exception as e:
                logger.warning(f"No se pudo limpiar cache: {e}")

            self._actualizar_progreso(
                nombre_modelo, estado="completado", entrenando=False,
                progreso=100.0, accuracy=float(best_accuracy),
                frames_procesados=total_frames, mensaje="Entrenamiento completado exitosamente",
                accuracy_por_clase=accuracy_por_clase
            )
            return True
        except Exception as e:
            logger.error(f"Error en entrenamiento: {e}")
            self._actualizar_progreso(nombre_modelo, estado="error", entrenando=False, mensaje=f"Error: {e}")
            raise
        finally:
            self._actualizar_progreso(nombre_modelo, entrenando=False)
            del train_loader, val_loader, model
            try:
                limpiar_carpeta_temporal(f"temp_entrenamiento_{nombre_modelo}")
            except Exception as e:
                logger.warning(f"No se pudo limpiar temp: {e}")
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _vincular_modelo_a_categorias(self, nombre_modelo: str, categoria_dataset_ids: List[int]) -> List[int]:
        with _sesion_entrenamiento() as db:
            modelo = db.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()
            if modelo is None:
                return []
            filas = db.query(CategoriaDataset.categoria_id).filter(
                CategoriaDataset.id.in_(categoria_dataset_ids),
                CategoriaDataset.categoria_id.isnot(None),
            ).all()
            ids_categoria = sorted({int(f[0]) for f in filas})
            if not ids_categoria:
                return []
            db.query(Categoria).filter(Categoria.id.in_(ids_categoria)).update(
                {"modelo_ia_id": modelo.id}, synchronize_session=False
            )
            db.commit()
            return ids_categoria

    def planificar_segun_modo(self, categoria_ids: List[int], modo: Optional[str] = None,
                              nombre_base: Optional[str] = None) -> Dict[str, Any]:
        modo_resuelto = resolver_modo(modo)
        grupos = construir_grupos(modo_resuelto, categoria_ids, self._nombres_categorias(categoria_ids))
        base = (nombre_base or "").strip()
        sello = datetime.now().strftime('%Y%m%d_%H%M%S')

        with _sesion_entrenamiento() as db:
            usados = {str(f[0]).lower() for f in db.query(ModeloIA.nombre).all()}

        nombres: List[str] = []
        for g in grupos:
            etiqueta = slug(g.etiqueta)

            if modo_resuelto is ModoEntrenamiento.MULTI_MODELO:
                raiz = f"{etiqueta}_{base}" if base else etiqueta
                raiz = raiz[:50]
                nombre = raiz
                contador = 2
                while nombre.lower() in usados:
                    nombre = f"{raiz}_{contador}"
                    contador += 1
            else:
                nombre = base or f"modelo_{etiqueta}_{sello}"
                if nombre.lower() in usados:
                    nombre = f"{nombre}_{sello}"

            usados.add(nombre.lower())
            nombres.append(nombre)

        modelos = [
            {"nombre": n, "etiqueta": g.etiqueta, "categoria_ids": list(g.categoria_ids)}
            for n, g in zip(nombres, grupos)
        ]
        return {"modo": modo_resuelto.value, "modelos": modelos}

    def ejecutar_plan(self, plan: Dict[str, Any], epochs: int,
                      desactivar_otros: bool = True,
                      vincular_categorias: bool = True) -> Dict[str, Any]:
        modo_resuelto = resolver_modo(plan["modo"])

        resultados = []
        for item in plan["modelos"]:
            nombre = item["nombre"]
            try:
                activado = self.entrenar(
                    nombre, list(item["categoria_ids"]), epochs,
                    desactivar_otros=desactivar_otros,
                    etiqueta_categoria=item["etiqueta"],
                    modo=modo_resuelto.value,
                    vincular_categorias=vincular_categorias,
                )
                resultados.append({"categoria": item["etiqueta"], "categoria_ids": list(item["categoria_ids"]),
                                   "modelo": nombre, "estado": "ok" if activado else "rechazado"})
            except Exception as e:
                if modo_resuelto is ModoEntrenamiento.MODELO_UNICO:
                    raise
                logger.error(f"Categoría '{item['etiqueta']}' falló: {e}")
                resultados.append({"categoria": item["etiqueta"], "categoria_ids": list(item["categoria_ids"]),
                                   "modelo": nombre, "estado": "error", "error": str(e)})

        return {
            "modo": modo_resuelto.value,
            "resultados": resultados,
            "exitosos": sum(r["estado"] == "ok" for r in resultados),
            "rechazados": sum(r["estado"] == "rechazado" for r in resultados),
            "fallidos": sum(r["estado"] == "error" for r in resultados),
        }

    def entrenar_segun_modo(self, categoria_ids: List[int], epochs: int,
                            modo: Optional[str] = None,
                            desactivar_otros: bool = True,
                            vincular_categorias: bool = True,
                            nombre_base: Optional[str] = None) -> Dict[str, Any]:
        plan = self.planificar_segun_modo(categoria_ids, modo, nombre_base)
        return self.ejecutar_plan(plan, epochs, desactivar_otros, vincular_categorias)

    def _guardar_modelo(self, model, nombre_modelo: str, clases: List[str], accuracy: float,
                        tipos_senas: dict, accuracy_por_clase: Dict[str, float],
                        matriz_confusion: list) -> Path:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.synchronize()

        ruta_modelo = self.modelo_dir / f"{nombre_modelo}.pth"
        torch.save({
            'model_state_dict': model.state_dict(),
            'clases': clases,
            'num_clases': len(clases),
            'accuracy': float(accuracy),
            'accuracy_por_clase': accuracy_por_clase,
            'matriz_confusion': matriz_confusion,
            'num_frames': self.num_frames,
            'frames_estaticos': self.frames_estaticos_modelo,
            'arquitectura': 'ModeloAdaptativoSenas_LSTM',
            'framework': 'pytorch_lstm_keypoints',
            'extractor_version': f'secuencias_v{VERSION_SECUENCIAS}',
            'conserva_posicion': True,
            'normalizacion_una_mano': True,
            'tipos_senas': tipos_senas,
            'fecha_entrenamiento': datetime.now().isoformat(),
            'version': '11.0'
        }, str(ruta_modelo))

        try:
            respaldar_modelo_en_drive(ruta_modelo)
        except Exception as e:
            logger.warning(f"No se pudo respaldar en Drive: {e}")

        return ruta_modelo

    def _modelos_previos_de_categorias(self, db: Session, modelo_id: int,
                                       categoria_dataset_ids: List[int]) -> Tuple[List[int], Set[int]]:
        if not categoria_dataset_ids:
            return [], set()

        filas = db.query(CategoriaDataset.categoria_id).filter(
            CategoriaDataset.id.in_(categoria_dataset_ids),
            CategoriaDataset.categoria_id.isnot(None),
        ).all()
        ids_categoria = sorted({int(f[0]) for f in filas})

        previos: Set[int] = set()
        if ids_categoria:
            vinculados = db.query(Categoria.modelo_ia_id).filter(
                Categoria.id.in_(ids_categoria),
                Categoria.modelo_ia_id.isnot(None),
            ).all()
            previos.update(int(f[0]) for f in vinculados)

        claves = {str(i) for i in categoria_dataset_ids}
        activos = db.query(ModeloIA).filter(ModeloIA.activo == True, ModeloIA.id != modelo_id).all()
        for m in activos:
            cpc = m.clases_por_categoria or {}
            if isinstance(cpc, str):
                try:
                    cpc = json.loads(cpc)
                except Exception:
                    cpc = {}
            llaves = {str(k) for k in cpc.keys()} if isinstance(cpc, dict) else set()
            if llaves and llaves <= claves:
                previos.add(int(m.id))

        previos.discard(int(modelo_id))
        return ids_categoria, previos

    def _regresiones_contra_previos(self, db: Session, previos: Set[int],
                                    accuracy_por_clase: Dict[str, float],
                                    accuracy_global: float, umbral: float) -> List[Dict[str, Any]]:
        from app.modelos.version_modelo import VersionModelo

        regresiones: List[Dict[str, Any]] = []
        for previo_id in sorted(previos):
            previo = db.query(ModeloIA).filter(ModeloIA.id == previo_id).first()
            if previo is None:
                continue

            version = db.query(VersionModelo).filter(
                VersionModelo.modelo_id == previo_id
            ).order_by(VersionModelo.fecha.desc()).first()

            viejas = (version.accuracy_por_clase if version and version.accuracy_por_clase else {}) or {}
            comparadas = False

            for clase, acc_vieja in viejas.items():
                if clase not in accuracy_por_clase:
                    continue
                comparadas = True
                acc_nueva = float(accuracy_por_clase[clase])
                delta = acc_nueva - float(acc_vieja)
                if delta < -umbral:
                    regresiones.append({
                        "clase": str(clase),
                        "delta": delta,
                        "acc_vieja": float(acc_vieja),
                        "acc_nueva": acc_nueva,
                    })

            if not comparadas and previo.accuracy:
                delta = float(accuracy_global) - float(previo.accuracy)
                if delta < -umbral:
                    regresiones.append({
                        "clase": "GLOBAL",
                        "delta": delta,
                        "acc_vieja": float(previo.accuracy),
                        "acc_nueva": float(accuracy_global),
                    })

        return regresiones

    def _aplicar_reemplazo_por_categoria(self, db: Session, modelo_id: int, ids_categoria: List[int],
                                         previos: Set[int], vincular: bool) -> None:
        for previo_id in previos:
            consulta = db.query(Categoria.id).filter(Categoria.modelo_ia_id == previo_id)
            if ids_categoria:
                consulta = consulta.filter(~Categoria.id.in_(ids_categoria))
            usado_por_otras = consulta.first()
            if usado_por_otras is None:
                db.query(ModeloIA).filter(ModeloIA.id == previo_id).update(
                    {"activo": False}, synchronize_session=False
                )

        if vincular and ids_categoria:
            db.query(Categoria).filter(Categoria.id.in_(ids_categoria)).update(
                {"modelo_ia_id": modelo_id}, synchronize_session=False
            )

    def _actualizar_bd(self, db: Session, nombre_modelo: str, ruta_modelo: str,
                        clases: List[str], accuracy: float, epochs: int, total_videos: int,
                        desactivar_otros: bool = True, ruta_metadatos: Optional[str] = None,
                        parametros: Optional[int] = None, tamano_mb: Optional[float] = None,
                        accuracy_por_clase: Optional[Dict[str, float]] = None,
                        clases_por_categoria: Optional[Dict[str, List[str]]] = None,
                        categoria_ids: Optional[List[int]] = None,
                        modo: str = ModoEntrenamiento.MODELO_UNICO.value,
                        vincular_categorias: bool = False) -> bool:
        por_categoria = resolver_modo(modo) is ModoEntrenamiento.MULTI_MODELO
        ultimo_error = None
        for intento in range(3):
            try:
                _asumir_rol_entrenamiento(db)
                modelo_db = db.query(ModeloIA).filter(ModeloIA.nombre == nombre_modelo).first()

                if not modelo_db:
                    modelo_db = ModeloIA(nombre=nombre_modelo, version="11.0", ruta_archivo=ruta_modelo, ruta_metadatos=ruta_metadatos,
                        parametros=parametros, tamaño_mb=tamano_mb, bidirectional=False, tipo_modelo="LSTM",
                        accuracy=round(float(accuracy), 6), num_clases=len(clases), clases_json=json.dumps(clases, ensure_ascii=False),
                        clases_por_categoria=clases_por_categoria,
                        total_imagenes=total_videos, epocas_entrenamiento=epochs, arquitectura="LSTM_Keypoints_Unificado",
                        entrenando=False, activo=False, fecha_entrenamiento=datetime.now(), num_frames=self.num_frames,
                        extractor_version=str(VERSION_SECUENCIAS),
                        origen="entrenado_local", descripcion=f"Modelo {len(clases)} clases")
                    db.add(modelo_db)
                    db.flush()
                else:
                    modelo_db.ruta_archivo = ruta_modelo
                    modelo_db.ruta_metadatos = ruta_metadatos
                    modelo_db.parametros = parametros
                    modelo_db.tamaño_mb = tamano_mb
                    modelo_db.accuracy = round(float(accuracy), 6)
                    modelo_db.num_clases = len(clases)
                    modelo_db.clases_json = json.dumps(clases, ensure_ascii=False)
                    modelo_db.clases_por_categoria = clases_por_categoria
                    modelo_db.total_imagenes = total_videos
                    modelo_db.epocas_entrenamiento = epochs
                    modelo_db.entrenando = False
                    modelo_db.fecha_entrenamiento = datetime.now()
                    modelo_db.extractor_version = str(VERSION_SECUENCIAS)

                from app.servicios.gestor_versiones import validar_antes_de_activar, registrar_version
                from app.modelos.version_modelo import VersionModelo

                try:
                    umbral_env = float(os.getenv("ROLLBACK_UMBRAL_REGRESION", "0.05"))
                except (TypeError, ValueError):
                    umbral_env = 0.05

                ids_categoria: List[int] = []
                previos: Set[int] = set()

                if por_categoria:
                    ids_categoria, previos = self._modelos_previos_de_categorias(
                        db, modelo_db.id, categoria_ids or []
                    )
                    regresiones = self._regresiones_contra_previos(
                        db, previos, accuracy_por_clase or {}, float(accuracy), umbral_env
                    ) if desactivar_otros else []
                else:
                    regresiones = validar_antes_de_activar(
                        db,
                        nombre_modelo,
                        accuracy_por_clase or {},
                        umbral_regresion=umbral_env,
                        categoria_ids=categoria_ids,
                    )

                if regresiones and desactivar_otros:
                    modelo_db.activo = False
                    try:
                        db.add(VersionModelo(
                            modelo_id=modelo_db.id,
                            nombre_modelo=modelo_db.nombre,
                            accuracy_por_clase=accuracy_por_clase or {},
                            accuracy_global=float(accuracy),
                            activa=False,
                            motivo_inactividad=(
                                f"Rechazada por regresión en {len(regresiones)} clase(s): "
                                + ", ".join(f"{r['clase']} {r['delta']:+.2%}" for r in regresiones)
                            )[:255],
                        ))
                    except Exception as e:
                        logger.warning(f"No se pudo registrar versión rechazada: {e}")
                    db.commit()
                    self._actualizar_progreso(
                        nombre_modelo,
                        estado="completado_con_regresion",
                        regresiones=regresiones,
                        entrenando=False,
                        mensaje=f"Modelo entrenado pero NO activado por regresión en {len(regresiones)} clase(s)",
                    )
                    logger.warning(f"Modelo {nombre_modelo} NO activado por regresión: {regresiones}")
                    return False

                if por_categoria:
                    if desactivar_otros:
                        self._aplicar_reemplazo_por_categoria(
                            db, modelo_db.id, ids_categoria, previos, vincular_categorias
                        )
                    elif vincular_categorias and ids_categoria:
                        db.query(Categoria).filter(Categoria.id.in_(ids_categoria)).update(
                            {"modelo_ia_id": modelo_db.id}, synchronize_session=False
                        )
                elif desactivar_otros:
                    db.query(ModeloIA).filter(ModeloIA.activo == True, ModeloIA.id != modelo_db.id).update({"activo": False}, synchronize_session=False)

                modelo_db.activo = True
                registrar_version(db, modelo_db, accuracy_por_clase or {})
                db.commit()
                logger.info(f"Modelo {nombre_modelo} activado exitosamente")
                return True
            except Exception as e:
                ultimo_error = e
                db.rollback()
                db = SessionLocal()
        raise ultimo_error


servicio_entrenamiento = ServicioEntrenamientoUnificado()