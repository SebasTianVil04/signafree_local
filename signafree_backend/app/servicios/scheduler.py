import datetime
import logging

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from ..utilidades.base_datos import engine
from .canary import evaluar_todos_los_canarys

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler = None
_LOCK_ID = 918273645
_lock_conn = None
_lock_engine = None


def _get_lock_engine():
    global _lock_engine
    if _lock_engine is None:
        _lock_engine = create_engine(engine.url, poolclass=NullPool)
    return _lock_engine


def _job_evaluar_canarys() -> None:
    try:
        evaluar_todos_los_canarys()
    except Exception as e:
        logger.error(f"[SCHEDULER] Error en job canarys: {e}", exc_info=True)


def _try_acquire_lock() -> bool:
    global _lock_conn
    _lock_conn = _get_lock_engine().connect()
    try:
        row = _lock_conn.execute(
            text("SELECT pg_try_advisory_lock(:id), pg_backend_pid()"),
            {"id": _LOCK_ID},
        ).first()
        got = bool(row[0])
        backend_pid = int(row[1])
        if not got:
            logger.info(
                f"[SCHEDULER] lock {_LOCK_ID} ya tomado (backend_pid={backend_pid}). Skip."
            )
            _lock_conn.close()
            _lock_conn = None
            return False
        logger.info(
            f"[SCHEDULER] lock {_LOCK_ID} adquirido en backend_pid={backend_pid}"
        )
        return True
    except Exception:
        if _lock_conn:
            try:
                _lock_conn.close()
            except Exception:
                pass
            _lock_conn = None
        raise


def iniciar_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    if not _try_acquire_lock():
        return None

    jobstores = {
        "default": SQLAlchemyJobStore(engine=engine, tablename="apscheduler_jobs")
    }
    _scheduler = BackgroundScheduler(jobstores=jobstores, timezone="UTC")
    _scheduler.add_job(
        _job_evaluar_canarys,
        trigger="interval",
        hours=1,
        id="evaluar_canarys_horario",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.datetime.utcnow() + datetime.timedelta(minutes=5),
    )
    _scheduler.start()
    logger.info("[SCHEDULER] APScheduler iniciado (interval=1h, max_instances=1)")
    return _scheduler


def detener_scheduler() -> None:
    global _scheduler, _lock_conn
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("[SCHEDULER] APScheduler detenido")
    if _lock_conn is not None:
        try:
            _lock_conn.execute(
                text("SELECT pg_advisory_unlock(:id)"), {"id": _LOCK_ID}
            )
            _lock_conn.close()
            logger.info(f"[SCHEDULER] lock {_LOCK_ID} liberado")
        except Exception as e:
            logger.warning(f"[SCHEDULER] Error liberando lock: {e}")
        _lock_conn = None