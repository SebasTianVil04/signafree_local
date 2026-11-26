import os
import sys
from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from alembic import context

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.utilidades.base_datos import Base, engine_owner

from app.modelos.usuario import Usuario
from app.modelos.rol import Rol
from app.modelos.sesion_usuario import SesionUsuario
from app.modelos.categoria import Categoria
from app.modelos.leccion import Leccion
from app.modelos.clase import Clase
from app.modelos.progreso import ProgresoClase, ProgresoLeccion
from app.modelos.practica import Practica
from app.modelos.examen import Examen, PreguntaExamen, ResultadoExamen
from app.modelos.entrenamiento import Entrenamiento, ModeloIA
from app.modelos.estudio import SesionEstudio
from app.modelos.dataset import CategoriaDataset, VideoDataset, CalibracionUsuario
from app.modelos.tipo_categoria import TipoCategoria
from app.modelos.modelo_adaptativo import ModeloAdaptativoSenas
from app.modelos.catalogo_categoria import CatalogoCategoria
from app.modelos.version_modelo import VersionModelo
from app.modelos.ticket import TicketSoporte, TicketComentario

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

def run_migrations_offline() -> None:
    url = str(engine_owner.url)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online() -> None:
    connectable = engine_owner
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata
        )
        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()