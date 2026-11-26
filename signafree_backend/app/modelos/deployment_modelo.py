from sqlalchemy import Column, Integer, String, DateTime, Float, Text, ForeignKey, Index
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from ..utilidades.base_datos import Base


class CanaryDeployment(Base):
    __tablename__ = "canary_deployment"

    id = Column(Integer, primary_key=True, index=True)
    modelo_id = Column(Integer, ForeignKey("modelos_ia.id", ondelete="CASCADE"), nullable=False, index=True)
    categoria_id = Column(Integer, ForeignKey("categorias.id", ondelete="SET NULL"), nullable=True, index=True)
    modelo_control_id = Column(Integer, ForeignKey("modelos_ia.id", ondelete="SET NULL"), nullable=True)

    porcentaje_usuarios = Column(Integer, nullable=False, default=10)
    fecha_inicio = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    fecha_fin_planeada = Column(DateTime(timezone=True), nullable=False)
    fecha_cierre = Column(DateTime(timezone=True), nullable=True)

    estado = Column(String(20), nullable=False, default="activo", index=True)
    accuracy_viejo = Column(Float, nullable=True)
    accuracy_nuevo = Column(Float, nullable=True)
    muestras_viejo = Column(Integer, nullable=False, default=0)
    muestras_nuevo = Column(Integer, nullable=False, default=0)

    creado_por = Column(Integer, ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    razon_reversion = Column(Text, nullable=True)
    razon_promocion = Column(Text, nullable=True)

    __table_args__ = (
        Index("ix_canary_estado_categoria", "estado", "categoria_id"),
    )

    modelo = relationship("ModeloIA", foreign_keys=[modelo_id])
    modelo_control = relationship("ModeloIA", foreign_keys=[modelo_control_id])
    categoria = relationship("Categoria", foreign_keys=[categoria_id])