import os
import sys
from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from alembic import context

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.utilidades.base_datos import Base, engine_owner

# Importa todos los modelos para que Base.metadata conozca todas las tablas.
# Si falta un modelo aquí, autogenerate propondrá borrar su tabla.
import app.modelos  # noqa: F401
from app.modelos import (  # noqa: F401
    catalogo_categoria, categoria, clase, dataset, deployment_modelo, entrenamiento,
    estudio, examen, leccion, menu, mixins, practica, progreso, rol,
    sena_categoria, sesion_usuario, ticket, tipo_categoria, token_recuperacion,
    usuario, version_modelo,
)
from app.modelos.modelo_adaptativo import ModeloAdaptativoSenas  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Tablas que no son modelos SQLAlchemy y que no deben generar migraciones.
# apscheduler_jobs la crea y mantiene APScheduler (SQLAlchemyJobStore).
TABLAS_EXTERNAS = {"apscheduler_jobs"}


def incluir_objeto(objeto, nombre, tipo, reflected, compare_to):
    if tipo == "table" and nombre in TABLAS_EXTERNAS:
        return False
    if tipo == "index" and getattr(objeto, "table", None) is not None:
        if objeto.table.name in TABLAS_EXTERNAS:
            return False
    return True

def run_migrations_offline() -> None:
    url = str(engine_owner.url)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=incluir_objeto,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online() -> None:
    connectable = engine_owner
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=incluir_objeto,
        )
        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()