from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, JSON
from sqlalchemy.sql import func
from app.utilidades.base_datos import Base


class VersionModelo(Base):
    __tablename__ = "version_modelo"

    id = Column(Integer, primary_key=True, index=True)
    modelo_id = Column(Integer, ForeignKey("modelos_ia.id", ondelete="CASCADE"), nullable=False, index=True)
    nombre_modelo = Column(String(100), nullable=False)
    accuracy_por_clase = Column(JSON, nullable=True)
    accuracy_global = Column(Float, nullable=True)
    fecha = Column(DateTime(timezone=True), server_default=func.now())
    activa = Column(Boolean, default=True)
    motivo_inactividad = Column(String(255), nullable=True)
    reemplazada_por_id = Column(Integer, ForeignKey("version_modelo.id"), nullable=True)