from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.utilidades.base_datos import Base


class VersionModelo(Base):
    __tablename__ = "version_modelo"

    id = Column(Integer, primary_key=True, index=True)
    modelo_id = Column(Integer, ForeignKey("modelos_ia.id", ondelete="CASCADE"), nullable=False, index=True)
    nombre_modelo = Column(String(100), nullable=False)
    accuracy_global = Column(Float, nullable=True)
    fecha = Column(DateTime(timezone=True), server_default=func.now())
    activa = Column(Boolean, default=True)
    motivo_inactividad = Column(String(255), nullable=True)
    reemplazada_por_id = Column(Integer, ForeignKey("version_modelo.id"), nullable=True)

    accuracy_rel = relationship(
        "VersionAccuracyClase", back_populates="version",
        cascade="all, delete-orphan", order_by="VersionAccuracyClase.id",
    )

    @property
    def accuracy_por_clase(self):
        """Diccionario clase -> accuracy (vacío si no hay datos)."""
        return {a.clase: a.accuracy for a in self.accuracy_rel}

    @accuracy_por_clase.setter
    def accuracy_por_clase(self, valor):
        self.accuracy_rel = [
            VersionAccuracyClase(clase=str(k), accuracy=float(v))
            for k, v in (valor or {}).items()
        ]


class VersionAccuracyClase(Base):
    __tablename__ = "version_accuracy_clase"
    __table_args__ = (
        UniqueConstraint("version_id", "clase", name="uq_version_accuracy_clase"),
    )

    id = Column(Integer, primary_key=True)
    version_id = Column(Integer, ForeignKey("version_modelo.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    clase = Column(String(100), nullable=False)
    accuracy = Column(Float, nullable=False)

    version = relationship("VersionModelo", back_populates="accuracy_rel")