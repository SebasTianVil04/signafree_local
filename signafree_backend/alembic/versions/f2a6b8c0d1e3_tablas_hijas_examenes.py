"""tablas hijas para opciones de preguntas y respuestas de examen

Convierte dos columnas JSON en tablas relacionales:
- preguntas_examen.opciones  -> opciones_pregunta (clave, texto, orden)
- resultados_examenes.respuestas -> respuestas_examen (una fila por pregunta)

Los datos existentes se copian antes de eliminar las columnas JSON. Las
respuestas de preguntas que ya no existen quedan con pregunta_id nulo.

Revision ID: f2a6b8c0d1e3
Revises: e8f1a3b5c7d9
Create Date: 2026-12-18 10:00:00.000000

"""
import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2a6b8c0d1e3'
down_revision: Union[str, None] = 'e8f1a3b5c7d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _insp():
    return sa.inspect(op.get_bind())


def _columnas(tabla):
    return {c["name"] for c in _insp().get_columns(tabla)}


def _json(valor):
    """El driver puede entregar el JSON ya decodificado o como texto."""
    if valor is None or isinstance(valor, (dict, list)):
        return valor
    return json.loads(valor)


def _texto(valor):
    if valor is None:
        return None
    return valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)


def _crear_opciones():
    op.create_table(
        'opciones_pregunta',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('pregunta_id', sa.Integer(),
                  sa.ForeignKey('preguntas_examen.id', ondelete='CASCADE'), nullable=False),
        sa.Column('clave', sa.String(100), nullable=False),
        sa.Column('texto', sa.Text(), nullable=False),
        sa.Column('orden', sa.Integer(), nullable=False, server_default='0'),
        sa.UniqueConstraint('pregunta_id', 'clave', name='uq_opciones_pregunta_clave'),
    )
    op.create_index('ix_opciones_pregunta_pregunta_id', 'opciones_pregunta', ['pregunta_id'])


def _crear_respuestas():
    op.create_table(
        'respuestas_examen',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('resultado_id', sa.Integer(),
                  sa.ForeignKey('resultados_examenes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('pregunta_id', sa.Integer(),
                  sa.ForeignKey('preguntas_examen.id', ondelete='SET NULL'), nullable=True),
        sa.Column('respuesta_usuario', sa.Text(), nullable=True),
        sa.Column('respuesta_correcta', sa.Text(), nullable=True),
        sa.Column('es_correcta', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('puntos_obtenidos', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('puntos_maximos', sa.Integer(), nullable=False, server_default='0'),
        sa.UniqueConstraint('resultado_id', 'pregunta_id',
                            name='uq_respuestas_examen_resultado_pregunta'),
    )
    op.create_index('ix_respuestas_examen_resultado_id', 'respuestas_examen', ['resultado_id'])
    op.create_index('ix_respuestas_examen_pregunta_id', 'respuestas_examen', ['pregunta_id'])


def upgrade() -> None:
    bind = op.get_bind()
    tablas = _insp().get_table_names()

    if 'opciones_pregunta' not in tablas:
        _crear_opciones()
    if 'respuestas_examen' not in tablas:
        _crear_respuestas()

    # 1) opciones JSON -> filas
    if 'opciones' in _columnas('preguntas_examen'):
        filas = []
        for pregunta_id, opciones in bind.execute(
            sa.text("SELECT id, opciones FROM preguntas_examen WHERE opciones IS NOT NULL")
        ).fetchall():
            datos = _json(opciones) or {}
            items = datos.items() if isinstance(datos, dict) else enumerate(datos)
            for orden, (clave, texto) in enumerate(items):
                filas.append({
                    'p': pregunta_id, 'c': str(clave),
                    't': '' if texto is None else _texto(texto), 'o': orden,
                })
        if filas:
            bind.execute(
                sa.text("INSERT INTO opciones_pregunta (pregunta_id, clave, texto, orden) "
                        "VALUES (:p, :c, :t, :o) ON CONFLICT DO NOTHING"),
                filas,
            )
        op.drop_column('preguntas_examen', 'opciones')

    # 2) respuestas JSON -> filas
    if 'respuestas' in _columnas('resultados_examenes'):
        preguntas_vigentes = {r[0] for r in bind.execute(
            sa.text("SELECT id FROM preguntas_examen")).fetchall()}
        filas = []
        for resultado_id, respuestas in bind.execute(
            sa.text("SELECT id, respuestas FROM resultados_examenes WHERE respuestas IS NOT NULL")
        ).fetchall():
            datos = _json(respuestas) or {}
            for clave, det in datos.items():
                det = det if isinstance(det, dict) else {}
                try:
                    pid = int(clave)
                except (TypeError, ValueError):
                    pid = None
                if pid not in preguntas_vigentes:
                    pid = None
                filas.append({
                    'r': resultado_id, 'p': pid,
                    'u': _texto(det.get('respuesta_usuario')),
                    'c': _texto(det.get('respuesta_correcta')),
                    'e': bool(det.get('es_correcta', False)),
                    'po': int(det.get('puntos_obtenidos') or 0),
                    'pm': int(det.get('puntos_maximos') or 0),
                })
        if filas:
            bind.execute(
                sa.text(
                    "INSERT INTO respuestas_examen (resultado_id, pregunta_id, respuesta_usuario, "
                    "respuesta_correcta, es_correcta, puntos_obtenidos, puntos_maximos) "
                    "VALUES (:r, :p, :u, :c, :e, :po, :pm) ON CONFLICT DO NOTHING"
                ),
                filas,
            )
        op.drop_column('resultados_examenes', 'respuestas')


def downgrade() -> None:
    bind = op.get_bind()
    tablas = _insp().get_table_names()

    # 1) filas -> opciones JSON
    if 'opciones' not in _columnas('preguntas_examen'):
        op.add_column('preguntas_examen', sa.Column('opciones', sa.JSON(), nullable=True))
    if 'opciones_pregunta' in tablas:
        por_pregunta = {}
        for pid, clave, texto in bind.execute(sa.text(
            "SELECT pregunta_id, clave, texto FROM opciones_pregunta ORDER BY pregunta_id, orden, id"
        )).fetchall():
            por_pregunta.setdefault(pid, {})[clave] = texto
        for pid, datos in por_pregunta.items():
            bind.execute(
                sa.text("UPDATE preguntas_examen SET opciones = CAST(:j AS JSON) WHERE id = :id"),
                {'j': json.dumps(datos, ensure_ascii=False), 'id': pid},
            )
        op.drop_table('opciones_pregunta')

    # 2) filas -> respuestas JSON (las filas sin pregunta se pierden: el JSON no admite esa clave)
    if 'respuestas' not in _columnas('resultados_examenes'):
        op.add_column('resultados_examenes', sa.Column('respuestas', sa.JSON(), nullable=True))
    if 'respuestas_examen' in tablas:
        por_resultado = {}
        for rid, pid, ru, rc, es, po, pm in bind.execute(sa.text(
            "SELECT resultado_id, pregunta_id, respuesta_usuario, respuesta_correcta, "
            "es_correcta, puntos_obtenidos, puntos_maximos FROM respuestas_examen "
            "WHERE pregunta_id IS NOT NULL ORDER BY id"
        )).fetchall():
            por_resultado.setdefault(rid, {})[str(pid)] = {
                'respuesta_usuario': ru,
                'respuesta_correcta': rc,
                'es_correcta': bool(es),
                'puntos_obtenidos': po,
                'puntos_maximos': pm,
            }
        for rid, datos in por_resultado.items():
            bind.execute(
                sa.text("UPDATE resultados_examenes SET respuestas = CAST(:j AS JSON) WHERE id = :id"),
                {'j': json.dumps(datos, ensure_ascii=False), 'id': rid},
            )
        op.drop_table('respuestas_examen')
