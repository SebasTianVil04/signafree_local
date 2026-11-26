from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.utilidades.base_datos import Base


class CatalogoCategoria(Base):
    __tablename__ = "catalogo_categoria"

    id = Column(Integer, primary_key=True, index=True)
    categoria_id = Column(Integer, ForeignKey("categorias.id", ondelete="CASCADE"), nullable=True, index=True)
    nombre = Column(String(100), unique=True, nullable=False, index=True)
    version = Column(Integer, default=1, nullable=False)
    yaml_raw = Column(Text, nullable=True)
    config_json = Column(JSON, nullable=False)
    activo = Column(Boolean, default=True, nullable=False)
    fecha_actualizacion = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    pares_confusion = relationship("ParConfusion", back_populates="catalogo", cascade="all, delete-orphan")


class ParConfusion(Base):
    __tablename__ = "par_confusion"

    id = Column(Integer, primary_key=True, index=True)
    catalogo_id = Column(Integer, ForeignKey("catalogo_categoria.id", ondelete="CASCADE"), nullable=False, index=True)
    clase_origen = Column(String(100), nullable=False, index=True)
    clase_confundida = Column(String(100), nullable=False, index=True)
    frecuencia = Column(Float, default=0.0, nullable=False)
    severidad = Column(Float, nullable=True)
    origen = Column(String(20), default="manual", nullable=False)
    activo = Column(Boolean, default=True, nullable=False)

    catalogo = relationship("CatalogoCategoria", back_populates="pares_confusion")

    __table_args__ = (
        UniqueConstraint('clase_origen', 'clase_confundida', name='uix_origen_confundida'),
    )