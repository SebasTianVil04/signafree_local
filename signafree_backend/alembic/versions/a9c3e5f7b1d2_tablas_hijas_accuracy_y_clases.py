"""tablas hijas para accuracy por clase y clases por categoría de modelos

- version_modelo.accuracy_por_clase (JSON) -> version_accuracy_clase
- modelos_ia.clases_por_categoria (JSON)   -> modelo_clases_categoria

Los datos existentes se copian antes de eliminar las columnas JSON. El
downgrade reconstruye los JSON a partir de las filas.

Revision ID: a9c3e5f7b1d2
Revises: f2a6b8c0d1e3
Create Date: 2026-12-18 11:00:00.000000

"""
import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a9c3e5f7b1d2'
down_revision: Union[str, None] = 'f2a6b8c0d1e3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _insp():
    return sa.inspect(op.get_bind())


def _columnas(tabla):
    return {c["name"] for c in _insp().get_columns(tabla)}


def _json(valor):
    if valor is None or isinstance(valor, (dict, list)):
        return valor
    return json.loads(valor)


def _crear_accuracy():
    op.create_table(
        'version_accuracy_clase',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('version_id', sa.Integer(),
                  sa.ForeignKey('version_modelo.id', ondelete='CASCADE'), nullable=False),
        sa.Column('clase', sa.String(100), nullable=False),
        sa.Column('accuracy', sa.Float(), nullable=False),
        sa.UniqueConstraint('version_id', 'clase', name='uq_version_accuracy_clase'),
    )
    op.create_index('ix_version_accuracy_clase_version_id', 'version_accuracy_clase', ['version_id'])


def _crear_clases_categoria():
    op.create_table(
        'modelo_clases_categoria',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('modelo_id', sa.Integer(),
                  sa.ForeignKey('modelos_ia.id', ondelete='CASCADE'), nullable=False),
        sa.Column('categoria', sa.String(100), nullable=False),
        sa.Column('clase', sa.String(100), nullable=False),
        sa.Column('orden', sa.Integer(), nullable=False, server_default='0'),
        sa.UniqueConstraint('modelo_id', 'categoria', 'clase', name='uq_modelo_clases_categoria'),
    )
    op.create_index('ix_modelo_clases_categoria_modelo_id', 'modelo_clases_categoria', ['modelo_id'])


def upgrade() -> None:
    bind = op.get_bind()
    tablas = _insp().get_table_names()

    if 'version_accuracy_clase' not in tablas:
        _crear_accuracy()
    if 'modelo_clases_categoria' not in tablas:
        _crear_clases_categoria()

    # 1) accuracy JSON -> filas
    if 'accuracy_por_clase' in _columnas('version_modelo'):
        filas = []
        for vid, datos in bind.execute(sa.text(
            "SELECT id, accuracy_por_clase FROM version_modelo WHERE accuracy_por_clase IS NOT NULL"
        )).fetchall():
            for clase, acc in (_json(datos) or {}).items():
                try:
                    valor = float(acc)
                except (TypeError, ValueError):
                    continue
                filas.append({'v': vid, 'c': str(clase), 'a': valor})
        if filas:
            bind.execute(sa.text(
                "INSERT INTO version_accuracy_clase (version_id, clase, accuracy) "
                "VALUES (:v, :c, :a) ON CONFLICT DO NOTHING"), filas)
        op.drop_column('version_modelo', 'accuracy_por_clase')

    # 2) clases por categoría JSON -> filas (orden global para conservar el orden)
    if 'clases_por_categoria' in _columnas('modelos_ia'):
        filas = []
        for mid, datos in bind.execute(sa.text(
            "SELECT id, clases_por_categoria FROM modelos_ia WHERE clases_por_categoria IS NOT NULL"
        )).fetchall():
            orden = 0
            for categoria, clases in (_json(datos) or {}).items():
                for clase in (clases or []):
                    filas.append({'m': mid, 'k': str(categoria), 'c': str(clase), 'o': orden})
                    orden += 1
        if filas:
            bind.execute(sa.text(
                "INSERT INTO modelo_clases_categoria (modelo_id, categoria, clase, orden) "
                "VALUES (:m, :k, :c, :o) ON CONFLICT DO NOTHING"), filas)
        op.drop_column('modelos_ia', 'clases_por_categoria')


def downgrade() -> None:
    bind = op.get_bind()
    tablas = _insp().get_table_names()

    if 'accuracy_por_clase' not in _columnas('version_modelo'):
        op.add_column('version_modelo', sa.Column('accuracy_por_clase', sa.JSON(), nullable=True))
    if 'version_accuracy_clase' in tablas:
        por_version = {}
        for vid, clase, acc in bind.execute(sa.text(
            "SELECT version_id, clase, accuracy FROM version_accuracy_clase ORDER BY id"
        )).fetchall():
            por_version.setdefault(vid, {})[clase] = acc
        for vid, datos in por_version.items():
            bind.execute(
                sa.text("UPDATE version_modelo SET accuracy_por_clase = CAST(:j AS JSON) WHERE id = :id"),
                {'j': json.dumps(datos, ensure_ascii=False), 'id': vid},
            )
        op.drop_table('version_accuracy_clase')

    if 'clases_por_categoria' not in _columnas('modelos_ia'):
        op.add_column('modelos_ia', sa.Column('clases_por_categoria', sa.JSON(), nullable=True))
    if 'modelo_clases_categoria' in tablas:
        por_modelo = {}
        for mid, categoria, clase in bind.execute(sa.text(
            "SELECT modelo_id, categoria, clase FROM modelo_clases_categoria ORDER BY modelo_id, orden, id"
        )).fetchall():
            por_modelo.setdefault(mid, {}).setdefault(categoria, []).append(clase)
        for mid, datos in por_modelo.items():
            bind.execute(
                sa.text("UPDATE modelos_ia SET clases_por_categoria = CAST(:j AS JSON) WHERE id = :id"),
                {'j': json.dumps(datos, ensure_ascii=False), 'id': mid},
            )
        op.drop_table('modelo_clases_categoria')
