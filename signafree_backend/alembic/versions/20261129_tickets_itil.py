from alembic import op
import sqlalchemy as sa

revision = "tickets_itil_001"
down_revision = "apscheduler_jobs_001"
branch_labels = None
depends_on = None


def _columnas_existentes(tabla: str) -> set:
    # Idempotente: 0001_initial crea el esquema completo con create_all,
    # así que en una BD nueva estas columnas ya existen.
    insp = sa.inspect(op.get_bind())
    return {c["name"] for c in insp.get_columns(tabla)}


def _indices_existentes(tabla: str) -> set:
    insp = sa.inspect(op.get_bind())
    return {i["name"] for i in insp.get_indexes(tabla)}


def upgrade() -> None:
    existentes = _columnas_existentes("tickets_soporte")
    nuevas = [
        ("impacto", sa.String(length=20)),
        ("urgencia", sa.String(length=20)),
        ("prioridad_p1p4", sa.String(length=3)),
        ("categoria_incidente", sa.String(length=40)),
        ("fecha_primera_respuesta", sa.DateTime()),
        ("fecha_escalamiento", sa.DateTime()),
        ("nivel_escalamiento", sa.String(length=20)),
        ("fecha_resolucion", sa.DateTime()),
        ("sla_respuesta_min", sa.Integer()),
        ("sla_resolucion_min", sa.Integer()),
    ]
    for nombre, tipo in nuevas:
        if nombre not in existentes:
            op.add_column("tickets_soporte", sa.Column(nombre, tipo, nullable=True))

    indices = _indices_existentes("tickets_soporte")
    if "ix_tickets_soporte_prioridad_p1p4" not in indices:
        op.create_index("ix_tickets_soporte_prioridad_p1p4", "tickets_soporte", ["prioridad_p1p4"])
    if "ix_tickets_soporte_categoria_incidente" not in indices:
        op.create_index("ix_tickets_soporte_categoria_incidente", "tickets_soporte", ["categoria_incidente"])




def downgrade() -> None:
    op.drop_index("ix_tickets_soporte_categoria_incidente", table_name="tickets_soporte")
    op.drop_index("ix_tickets_soporte_prioridad_p1p4", table_name="tickets_soporte")
    op.drop_column("tickets_soporte", "sla_resolucion_min")
    op.drop_column("tickets_soporte", "sla_respuesta_min")
    op.drop_column("tickets_soporte", "fecha_resolucion")
    op.drop_column("tickets_soporte", "nivel_escalamiento")
    op.drop_column("tickets_soporte", "fecha_escalamiento")
    op.drop_column("tickets_soporte", "fecha_primera_respuesta")
    op.drop_column("tickets_soporte", "categoria_incidente")
    op.drop_column("tickets_soporte", "prioridad_p1p4")
    op.drop_column("tickets_soporte", "urgencia")
    op.drop_column("tickets_soporte", "impacto")
