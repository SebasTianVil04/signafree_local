import os
import threading
import time
from typing import Optional

from prometheus_client import Counter, Gauge, Histogram

_BUCKETS = (0.05, 0.1, 0.2, 0.3, 0.5, 0.8, 1, 1.5, 2, 3, 5, 10)
_MODOS = ("DINAMICA", "ESTATICA", "OTRO")
_MODOS_VALIDOS = ("DINAMICA", "ESTATICA")
_FUENTES = ("cliente", "servidor", "otra")
_FUENTES_VALIDAS = ("cliente", "servidor")
_RESULTADOS = ("correcta", "incorrecta", "fallida", "sin_esperada")
_INTERVALO_RECURSOS = 5.0

_NUMEROS_TEXTO = {
    "CERO": "0",
    "UNO": "1",
    "UN": "1",
    "DOS": "2",
    "TRES": "3",
    "CUATRO": "4",
    "CINCO": "5",
    "SEIS": "6",
    "SIETE": "7",
    "OCHO": "8",
    "NUEVE": "9",
    "DIEZ": "10",
}

try:
    _TAMANO_PAGINA = os.sysconf("SC_PAGE_SIZE")
except (AttributeError, ValueError, OSError):
    _TAMANO_PAGINA = 4096

RECO_SERVIDOR = Histogram(
    "signafree_reco_servidor_seconds",
    "Tiempo total de procesamiento del reconocimiento en el servidor",
    ["usuario", "modo", "fuente"],
    buckets=_BUCKETS,
)

RECO_INFERENCIA = Histogram(
    "signafree_reco_inferencia_seconds",
    "Tiempo de inferencia del modelo",
    ["usuario", "modo"],
    buckets=_BUCKETS,
)

RECO_PERCIBIDO = Histogram(
    "signafree_reco_percibido_seconds",
    "Tiempo percibido por el usuario",
    ["usuario", "modo"],
    buckets=_BUCKETS,
)

RECO_ULTIMO_SERVIDOR = Gauge(
    "signafree_reco_ultimo_servidor_seconds",
    "Último tiempo de servidor registrado",
    ["usuario"],
    multiprocess_mode="livemostrecent",
)

RECO_ULTIMO_PERCIBIDO = Gauge(
    "signafree_reco_ultimo_percibido_seconds",
    "Último tiempo percibido registrado",
    ["usuario"],
    multiprocess_mode="livemostrecent",
)

RECO_INTENTOS = Counter(
    "signafree_reco_intentos_total",
    "Intentos de reconocimiento",
    ["usuario", "resultado", "fuente"],
)

BACKEND_MEMORIA = Gauge(
    "signafree_backend_memoria_bytes",
    "Memoria residente de los procesos del backend",
    multiprocess_mode="livesum",
)

BACKEND_CPU = Counter(
    "signafree_backend_cpu_seconds_total",
    "Segundos de CPU consumidos por los procesos del backend",
)

RECO_PREDICCIONES = Counter(
    "signafree_reco_predictions_total",
    "Total de predicciones",
    ["modelo", "clase_esperada", "clase_predicha", "resultado"]
)

RECO_LATENCIA_MODELO = Histogram(
    "signafree_reco_latency_seconds",
    "Latencia de inferencia por modelo",
    ["modelo"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
)

RECO_CONFIANZA = Histogram(
    "signafree_reco_confidence",
    "Confianza de la predicción",
    ["clase"],
    buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
)

RECO_RECHAZOS = Counter(
    "signafree_reco_umbral_rechazo_total",
    "Predicciones rechazadas por umbral",
    ["clase"]
)

_hilo_recursos: Optional[threading.Thread] = None
_pid_hilo: Optional[int] = None
_usuarios_inicializados = set()
_lock_usuarios = threading.Lock()


def alias_usuario(usuario) -> str:
    for attr in ("nombre_usuario", "username", "nombre"):
        valor = getattr(usuario, attr, None)
        if valor:
            return str(valor)[:30]
    return f"usuario_{getattr(usuario, 'id', 'desconocido')}"


def _modo(modo: Optional[str]) -> str:
    m = str(modo or "").strip().upper()
    return m if m in _MODOS_VALIDOS else "OTRO"


def _fuente(fuente: Optional[str]) -> str:
    f = str(fuente or "").strip().lower()
    return f if f in _FUENTES_VALIDAS else "otra"


def _segundos(valor) -> float:
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return 0.0
    if v != v or v < 0:
        return 0.0
    return v


def _canonica(valor) -> str:
    if valor is None:
        return ""
    texto = " ".join(str(valor).strip().upper().split())
    return _NUMEROS_TEXTO.get(texto, texto)


def inicializar_usuario(usuario) -> None:
    try:
        u = alias_usuario(usuario)
        with _lock_usuarios:
            if u in _usuarios_inicializados:
                return
            _usuarios_inicializados.add(u)

        for fuente in _FUENTES:
            for resultado in _RESULTADOS:
                RECO_INTENTOS.labels(u, resultado, fuente)
            for modo in _MODOS:
                RECO_SERVIDOR.labels(u, modo, fuente)
        for modo in _MODOS:
            RECO_INFERENCIA.labels(u, modo)
            RECO_PERCIBIDO.labels(u, modo)
    except Exception:
        pass


def _leer_memoria_residente() -> Optional[int]:
    try:
        with open("/proc/self/statm", "r") as f:
            return int(f.read().split()[1]) * _TAMANO_PAGINA
    except Exception:
        return None


def _bucle_recursos() -> None:
    ultimo_cpu = time.process_time()
    while True:
        try:
            memoria = _leer_memoria_residente()
            if memoria is not None:
                BACKEND_MEMORIA.set(memoria)
            ahora_cpu = time.process_time()
            delta = ahora_cpu - ultimo_cpu
            ultimo_cpu = ahora_cpu
            if delta > 0:
                BACKEND_CPU.inc(delta)
        except Exception:
            pass
        time.sleep(_INTERVALO_RECURSOS)


def iniciar_metricas_recursos() -> None:
    global _hilo_recursos, _pid_hilo
    pid = os.getpid()
    if _hilo_recursos is not None and _hilo_recursos.is_alive() and _pid_hilo == pid:
        return
    _hilo_recursos = threading.Thread(target=_bucle_recursos, name="metricas-recursos", daemon=True)
    _pid_hilo = pid
    _hilo_recursos.start()


def registrar_reconocimiento(usuario, modo, fuente, t_total_s, t_inferencia_s,
                             sena_esperada=None, sena_detectada=None,
                             modelo="desconocido", confianza=0.0, rechazado=False):
    inicializar_usuario(usuario)
    u = alias_usuario(usuario)
    m = _modo(modo)
    f = _fuente(fuente)
    total = _segundos(t_total_s)
    inferencia = _segundos(t_inferencia_s)

    RECO_SERVIDOR.labels(u, m, f).observe(total)
    RECO_INFERENCIA.labels(u, m).observe(inferencia)
    RECO_ULTIMO_SERVIDOR.labels(u).set(total)

    esperada = _canonica(sena_esperada)
    detectada = _canonica(sena_detectada)

    if esperada:
        resultado = "correcta" if detectada == esperada else "incorrecta"
    else:
        resultado = "sin_esperada"

    RECO_INTENTOS.labels(u, resultado, f).inc()

    RECO_PREDICCIONES.labels(modelo, esperada or "N/A", detectada or "N/A", resultado).inc()
    RECO_LATENCIA_MODELO.labels(modelo).observe(inferencia)
    
    if detectada:
        RECO_CONFIANZA.labels(detectada).observe(confianza)
    
    if rechazado:
        RECO_RECHAZOS.labels(detectada or "N/A").inc()


def registrar_fallo(usuario, fuente="otra"):
    inicializar_usuario(usuario)
    RECO_INTENTOS.labels(alias_usuario(usuario), "fallida", _fuente(fuente)).inc()


def registrar_percibido(usuario, modo, t_total_s, correcto: Optional[bool] = None):
    inicializar_usuario(usuario)
    u = alias_usuario(usuario)
    total = _segundos(t_total_s)
    RECO_PERCIBIDO.labels(u, _modo(modo)).observe(total)
    RECO_ULTIMO_PERCIBIDO.labels(u).set(total)


iniciar_metricas_recursos()