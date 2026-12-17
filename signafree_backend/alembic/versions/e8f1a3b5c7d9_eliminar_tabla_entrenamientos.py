"""eliminar tabla entrenamientos (sin uso en el código)

La tabla 'entrenamientos' y su modelo Entrenamiento no tenían lecturas ni
escrituras en la aplicación. El modelo ModeloIA (modelos_ia) no se toca.

El downgrade recrea la estructura, pero NO restaura los datos: si la tabla
tenía filas, hacer respaldo antes de ejecutar upgrade.

Revision ID: e8f1a3b5c7d9
Revises: c7d2e9a4b1f3
Create Date: 2026-12-16 23:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e8f1a3b5c7d9'
down_revision: Union[str, None] = 'c7d2e9a4b1f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLA = "entrenamientos"


def _existe_tabla() -> bool:
    return TABLA in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    # Idempotente: en una BD nueva 0001_initial ya no crea esta tabla.
    if _existe_tabla():
        op.drop_table(TABLA)


def downgrade() -> None:
    if _existe_tabla():
        return
    op.create_table(
        TABLA,
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('usuario_id', sa.Integer(), sa.ForeignKey('usuarios.id'), nullable=False),
        sa.Column('nombre_sena', sa.String(255), nullable=False),
        sa.Column('descripcion', sa.Text(), nullable=True),
        sa.Column('categoria', sa.String(100), nullable=True),
        sa.Column('imagen_url', sa.String(500), nullable=False),
        sa.Column('puntos_mano', sa.JSON(), nullable=True),
        sa.Column('procesado', sa.Boolean(), nullable=True),
        sa.Column('aprobado', sa.Boolean(), nullable=True),
        sa.Column('usado_entrenamiento', sa.Boolean(), nullable=True),
        sa.Column('nombre_archivo', sa.String(500), nullable=False),
        sa.Column('tamaño_archivo', sa.Integer(), nullable=True),
        sa.Column('fecha_procesado', sa.DateTime(timezone=True), nullable=True),
        sa.Column('fecha_aprobado', sa.DateTime(timezone=True), nullable=True),
        sa.Column('creado_por_id', sa.Integer(),
                  sa.ForeignKey('usuarios.id', ondelete='SET NULL'), nullable=True),
        sa.Column('actualizado_por_id', sa.Integer(),
                  sa.ForeignKey('usuarios.id', ondelete='SET NULL'), nullable=True),
        sa.Column('fecha_creacion', sa.DateTime(timezone=True),
                  server_default=sa.text('now()'), nullable=False),
        sa.Column('fecha_actualizacion', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(f'ix_{TABLA}_id', TABLA, ['id'])
    op.create_index(f'ix_{TABLA}_creado_por_id', TABLA, ['creado_por_id'])
    op.create_index(f'ix_{TABLA}_actualizado_por_id', TABLA, ['actualizado_por_id'])
