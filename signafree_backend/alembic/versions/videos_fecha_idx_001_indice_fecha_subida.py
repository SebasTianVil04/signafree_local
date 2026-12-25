"""indice (fecha_subida, id) en videos_dataset para el listado ordenado de la galeria

La galeria pagina con ORDER BY fecha_subida DESC, id DESC. Sin indice, Postgres
ordena todos los videos en cada pagina. Un indice ascendente tambien sirve para
orden descendente (se recorre hacia atras).
"""
from alembic import op
import sqlalchemy as sa

revision = "videos_fecha_idx_001"
down_revision = ("tickets_itil_001", "a9c3e5f7b1d2")
branch_labels = None
depends_on = None

TABLA = "videos_dataset"
INDICE = "ix_videos_dataset_fecha_subida_id"


def _indices_existentes() -> set:
    insp = sa.inspect(op.get_bind())
    return {i["name"] for i in insp.get_indexes(TABLA)}


def upgrade() -> None:
    if INDICE not in _indices_existentes():
        op.create_index(INDICE, TABLA, ["fecha_subida", "id"])


def downgrade() -> None:
    if INDICE in _indices_existentes():
        op.drop_index(INDICE, table_name=TABLA)
