from alembic import op
import sqlalchemy as sa

revision = "canary_deployment_001"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Idempotente: 0001_initial ya crea la tabla desde los modelos en una BD nueva.
    if sa.inspect(op.get_bind()).has_table("canary_deployment"):
        return

    op.create_table(
        "canary_deployment",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("modelo_id", sa.Integer(), sa.ForeignKey("modelos_ia.id", ondelete="CASCADE"), nullable=False),
        sa.Column("categoria_id", sa.Integer(), sa.ForeignKey("categorias.id", ondelete="SET NULL"), nullable=True),
        sa.Column("modelo_control_id", sa.Integer(), sa.ForeignKey("modelos_ia.id", ondelete="SET NULL"), nullable=True),
        sa.Column("porcentaje_usuarios", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("fecha_inicio", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("fecha_fin_planeada", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fecha_cierre", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="activo"),
        sa.Column("accuracy_viejo", sa.Float(), nullable=True),
        sa.Column("accuracy_nuevo", sa.Float(), nullable=True),
        sa.Column("muestras_viejo", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("muestras_nuevo", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("creado_por", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("razon_reversion", sa.Text(), nullable=True),
        sa.Column("razon_promocion", sa.Text(), nullable=True),
    )
    op.create_index("ix_canary_deployment_modelo_id", "canary_deployment", ["modelo_id"])
    op.create_index("ix_canary_deployment_categoria_id", "canary_deployment", ["categoria_id"])
    op.create_index("ix_canary_deployment_estado", "canary_deployment", ["estado"])
    op.create_index("ix_canary_estado_categoria", "canary_deployment", ["estado", "categoria_id"])


def downgrade() -> None:
    op.drop_index("ix_canary_estado_categoria", table_name="canary_deployment")
    op.drop_index("ix_canary_deployment_estado", table_name="canary_deployment")
    op.drop_index("ix_canary_deployment_categoria_id", table_name="canary_deployment")
    op.drop_index("ix_canary_deployment_modelo_id", table_name="canary_deployment")
    op.drop_table("canary_deployment")