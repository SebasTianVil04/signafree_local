from alembic import op
import sqlalchemy as sa

revision = "tickets_itil_001"
down_revision = "apscheduler_jobs_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tickets_soporte", sa.Column("impacto", sa.String(length=20), nullable=True))
    op.add_column("tickets_soporte", sa.Column("urgencia", sa.String(length=20), nullable=True))
    op.add_column("tickets_soporte", sa.Column("prioridad_p1p4", sa.String(length=3), nullable=True))
    op.add_column("tickets_soporte", sa.Column("categoria_incidente", sa.String(length=40), nullable=True))
    op.add_column("tickets_soporte", sa.Column("fecha_primera_respuesta", sa.DateTime(), nullable=True))
    op.add_column("tickets_soporte", sa.Column("fecha_escalamiento", sa.DateTime(), nullable=True))
    op.add_column("tickets_soporte", sa.Column("nivel_escalamiento", sa.String(length=20), nullable=True))
    op.add_column("tickets_soporte", sa.Column("fecha_resolucion", sa.DateTime(), nullable=True))
    op.add_column("tickets_soporte", sa.Column("sla_respuesta_min", sa.Integer(), nullable=True))
    op.add_column("tickets_soporte", sa.Column("sla_resolucion_min", sa.Integer(), nullable=True))
    op.create_index("ix_tickets_soporte_prioridad_p1p4", "tickets_soporte", ["prioridad_p1p4"])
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
