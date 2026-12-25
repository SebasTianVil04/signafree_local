from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, Text, ForeignKey, Table, CheckConstraint, Index
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from ..utilidades.base_datos import Base
from .mixins import AuditoriaMixin

modelo_video_association = Table(
    'modelo_video_entrenamiento',
    Base.metadata,
    Column('modelo_id', Integer, ForeignKey('modelos_ia.id', ondelete='CASCADE'), primary_key=True),
    Column('video_id', Integer, ForeignKey('videos_dataset.id', ondelete='CASCADE'), primary_key=True),
    Column('fecha_asociacion', DateTime(timezone=True), server_default=func.now()),
    Column('contribucion_accuracy', Float, nullable=True),
    Column('creado_por_id', Integer, ForeignKey('usuarios.id', ondelete='SET NULL'), nullable=True)
)


class CalibracionUsuario(AuditoriaMixin, Base):
    __tablename__ = "calibraciones_usuario"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete='CASCADE'), nullable=False, index=True)
    ajustes_json = Column(Text, nullable=False)
    fecha_calibracion = Column(DateTime(timezone=True), server_default=func.now())
    activa = Column(Boolean, default=True, index=True)

    usuario = relationship("Usuario", back_populates="calibraciones", foreign_keys=[usuario_id])


class CategoriaDataset(AuditoriaMixin, Base):
    __tablename__ = "categorias_dataset"

    id = Column(Integer, primary_key=True, index=True)
    categoria_id = Column(Integer, ForeignKey("categorias.id", ondelete='CASCADE'), nullable=False, index=True)
    nombre = Column(String(100), nullable=False, unique=True, index=True)
    descripcion = Column(Text, nullable=True)
    activa = Column(Boolean, default=True, index=True)
    orden = Column(Integer, default=0)

    categoria_rel = relationship("Categoria", back_populates="dataset_categoria")
    videos = relationship("VideoDataset", back_populates="categoria", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<CategoriaDataset(id={self.id}, nombre='{self.nombre}', categoria_id={self.categoria_id})>"


class EstadoVideo:
    """Estado de revisión de un video del dataset (reemplaza procesado/aprobado/rechazado)."""
    PENDIENTE = "pendiente"    # subido, aún sin procesar
    PROCESADO = "procesado"    # procesado, esperando revisión
    APROBADO = "aprobado"
    RECHAZADO = "rechazado"


class VideoDataset(AuditoriaMixin, Base):
    __tablename__ = "videos_dataset"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('pendiente', 'procesado', 'aprobado', 'rechazado')",
            name="ck_videos_dataset_estado",
        ),
        Index("ix_videos_dataset_fecha_subida_id", "fecha_subida", "id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    categoria_id = Column(Integer, ForeignKey("categorias_dataset.id", ondelete='CASCADE'), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete='SET NULL'), nullable=True, index=True)

    sena = Column(String(50), nullable=False, index=True)
    ruta_video = Column(String(500), nullable=True)

    drive_file_id = Column(String(200), nullable=True, index=True)
    drive_url = Column(String(500), nullable=True)

    duracion_segundos = Column(Float, default=0.0)
    fps = Column(Float, default=30.0)
    resolucion = Column(String(100))
    tamaño_bytes = Column(Integer, nullable=True)
    formato = Column(String(10), nullable=True)
    mano_detectada = Column(String(20), nullable=True, index=True)
    notas = Column(Text, nullable=True)

    estado = Column(String(20), nullable=False, default=EstadoVideo.PENDIENTE,
                    server_default=EstadoVideo.PENDIENTE, index=True)
    usado_entrenamiento = Column(Boolean, default=False, index=True)

    frames_extraidos = Column(Integer, default=0)
    calidad_promedio = Column(Float, nullable=True)

    fecha_subida = Column(DateTime(timezone=True), server_default=func.now())
    fecha_procesado = Column(DateTime(timezone=True), nullable=True)
    fecha_aprobado = Column(DateTime(timezone=True), nullable=True)
    fecha_rechazado = Column(DateTime(timezone=True), nullable=True)

    categoria = relationship("CategoriaDataset", back_populates="videos")
    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    modelos_entrenados = relationship(
        "ModeloIA",
        secondary=modelo_video_association,
        back_populates="videos_entrenamiento"
    )

    # Propiedades de solo lectura para respuestas de la API. Para cambiar el
    # estado usar los métodos de abajo, nunca asignar estas propiedades.
    @property
    def procesado(self) -> bool:
        return self.estado != EstadoVideo.PENDIENTE

    @property
    def aprobado(self) -> bool:
        return self.estado == EstadoVideo.APROBADO

    @property
    def rechazado(self) -> bool:
        return self.estado == EstadoVideo.RECHAZADO

    def aprobar(self, ahora) -> None:
        self.estado = EstadoVideo.APROBADO
        self.fecha_aprobado = ahora
        self.fecha_rechazado = None

    def rechazar(self, ahora) -> None:
        self.estado = EstadoVideo.RECHAZADO
        self.fecha_rechazado = ahora

    def quitar_aprobacion(self) -> None:
        self.estado = EstadoVideo.PROCESADO if self.fecha_procesado else EstadoVideo.PENDIENTE

    def registrar_procesamiento(self, aprobado: bool, ahora) -> None:
        """Registra un nuevo procesamiento. Un video rechazado conserva su rechazo si no se aprueba."""
        self.fecha_procesado = ahora
        if aprobado:
            self.estado = EstadoVideo.APROBADO
            self.fecha_aprobado = ahora
        elif self.estado != EstadoVideo.RECHAZADO:
            self.estado = EstadoVideo.PROCESADO

    def __repr__(self):
        return f"<VideoDataset(id={self.id}, sena='{self.sena}', categoria_id={self.categoria_id})>"