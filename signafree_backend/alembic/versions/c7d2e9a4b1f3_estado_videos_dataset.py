"""reemplazar procesado/aprobado/rechazado por estado en videos_dataset

Revision ID: c7d2e9a4b1f3
Revises: a21091637555
Create Date: 2026-12-16 23:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7d2e9a4b1f3'
down_revision: Union[str, None] = 'a21091637555'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLA = "videos_dataset"
COLUMNA = "estado"
INDICE = "ix_videos_dataset_estado"
RESTRICCION = "ck_videos_dataset_estado"
VALORES = "('pendiente', 'procesado', 'aprobado', 'rechazado')"


def _inspector():
    return sa.inspect(op.get_bind())


def _columnas():
    return {c["name"] for c in _inspector().get_columns(TABLA)}


def _indices():
    return {i["name"] for i in _inspector().get_indexes(TABLA)}


def _restricciones():
    return {c["name"] for c in _inspector().get_check_constraints(TABLA)}


def upgrade() -> None:
    # Idempotente: en una BD nueva 0001_initial ya crea 'estado' y no las banderas.
    cols = _columnas()

    if COLUMNA not in cols:
        op.add_column(TABLA, sa.Column(COLUMNA, sa.String(20), nullable=False,
                                       server_default="pendiente"))
        if {"procesado", "aprobado", "rechazado"} <= cols:
            # Mismo orden de precedencia que usaba la API al mostrar el estado.
            op.execute(
                """
                UPDATE videos_dataset SET estado = CASE
                    WHEN aprobado IS TRUE THEN 'aprobado'
                    WHEN rechazado IS TRUE THEN 'rechazado'
                    WHEN procesado IS TRUE THEN 'procesado'
                    ELSE 'pendiente'
                END
                """
            )

    for antigua in ("procesado", "aprobado", "rechazado"):
        if antigua in cols:
            op.drop_column(TABLA, antigua)  # también elimina su índice

    if INDICE not in _indices():
        op.create_index(INDICE, TABLA, [COLUMNA])
    if RESTRICCION not in _restricciones():
        op.create_check_constraint(
            RESTRICCION, TABLA, f"{COLUMNA} IN {VALORES}"
        )


def downgrade() -> None:
    cols = _columnas()

    if RESTRICCION in _restricciones():
        op.drop_constraint(RESTRICCION, TABLA, type_="check")
    if INDICE in _indices():
        op.drop_index(INDICE, table_name=TABLA)

    for antigua in ("procesado", "aprobado", "rechazado"):
        if antigua not in cols:
            op.add_column(TABLA, sa.Column(antigua, sa.Boolean(), nullable=True))
            op.create_index(f"ix_{TABLA}_{antigua}", TABLA, [antigua])

    op.execute(
        """
        UPDATE videos_dataset SET
            procesado = (estado <> 'pendiente'),
            aprobado = (estado = 'aprobado'),
            rechazado = (estado = 'rechazado')
        """
    )

    op.drop_column(TABLA, COLUMNA)
