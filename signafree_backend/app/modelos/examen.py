from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, Float, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from ..utilidades.base_datos import Base
from .mixins import AuditoriaMixin


class Examen(AuditoriaMixin, Base):
    __tablename__ = "examenes"

    id = Column(Integer, primary_key=True, index=True)
    titulo = Column(String(255), nullable=False)
    descripcion = Column(Text, nullable=True)

    tipo = Column(String(50), nullable=False)
    nivel = Column(Integer, nullable=True)

    leccion_id = Column(Integer, ForeignKey("lecciones.id"), nullable=False)
    orden = Column(Integer, nullable=False, default=1)
    clases_requeridas = Column(Integer, nullable=False, default=0)
    requiere_todas_clases = Column(Boolean, default=False)

    tiempo_limite = Column(Integer, nullable=True)
    puntuacion_minima = Column(Float, default=70.0)

    activo = Column(Boolean, default=True)

    leccion = relationship("Leccion", back_populates="examenes")
    preguntas = relationship("PreguntaExamen", back_populates="examen", cascade="all, delete-orphan")
    resultados = relationship("ResultadoExamen", back_populates="examen", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Examen(id={self.id}, titulo='{self.titulo}', tipo='{self.tipo}', nivel={self.nivel})>"

    @property
    def total_preguntas(self):
        return len(self.preguntas)

    @property
    def puntos_totales(self):
        return sum(pregunta.puntos for pregunta in self.preguntas)

    @property
    def duracion_estimada(self):
        if self.tiempo_limite:
            return self.tiempo_limite
        return self.total_preguntas * 2


class PreguntaExamen(AuditoriaMixin, Base):
    __tablename__ = "preguntas_examen"

    id = Column(Integer, primary_key=True, index=True)

    examen_id = Column(Integer, ForeignKey("examenes.id"), nullable=False)
    leccion_id = Column(Integer, ForeignKey("lecciones.id"), nullable=True)

    pregunta = Column(Text, nullable=False)
    tipo_pregunta = Column(String(50), nullable=False)

    sena_esperada = Column(String(255), nullable=True)
    imagen_sena = Column(String(500), nullable=True)

    respuesta_correcta = Column(String(10), nullable=True)

    puntos = Column(Integer, default=10)
    orden = Column(Integer, nullable=False)

    examen = relationship("Examen", back_populates="preguntas")
    leccion = relationship("Leccion", back_populates="preguntas_examen")
    opciones_rel = relationship(
        "OpcionPregunta", back_populates="pregunta",
        cascade="all, delete-orphan", order_by="OpcionPregunta.orden",
    )

    @property
    def opciones(self):
        """Diccionario clave -> texto, o None si no tiene opciones."""
        if not self.opciones_rel:
            return None
        return {o.clave: o.texto for o in self.opciones_rel}

    @opciones.setter
    def opciones(self, valor):
        self.opciones_rel = [
            OpcionPregunta(clave=str(k), texto="" if v is None else str(v), orden=i)
            for i, (k, v) in enumerate((valor or {}).items())
        ]

    def __repr__(self):
        return f"<PreguntaExamen(id={self.id}, tipo='{self.tipo_pregunta}', examen_id={self.examen_id})>"

    def es_respuesta_correcta(self, respuesta_usuario: str) -> bool:
        if self.tipo_pregunta == 'multiple' or self.tipo_pregunta == 'verdadero_falso':
            return respuesta_usuario.strip().lower() == self.respuesta_correcta.strip().lower()
        elif self.tipo_pregunta == 'reconocimiento':
            return respuesta_usuario.strip().lower() == self.sena_esperada.strip().lower()
        return False


class ResultadoExamen(AuditoriaMixin, Base):
    __tablename__ = "resultados_examenes"

    id = Column(Integer, primary_key=True, index=True)

    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    examen_id = Column(Integer, ForeignKey("examenes.id"), nullable=False)

    puntuacion_obtenida = Column(Float, nullable=False)
    puntuacion_maxima = Column(Float, nullable=False)
    porcentaje = Column(Float, nullable=False)
    aprobado = Column(Boolean, nullable=False)

    tiempo_empleado = Column(Integer, nullable=True)

    fecha_inicio = Column(DateTime(timezone=True), nullable=False)
    fecha_finalizacion = Column(DateTime(timezone=True), nullable=False)

    usuario = relationship("Usuario", back_populates="resultados_examenes", foreign_keys=[usuario_id])
    examen = relationship("Examen", back_populates="resultados")
    detalle_respuestas = relationship(
        "RespuestaExamen", back_populates="resultado",
        cascade="all, delete-orphan", order_by="RespuestaExamen.id",
    )

    def __repr__(self):
        status = "APROBADO" if self.aprobado else "REPROBADO"
        return f"<ResultadoExamen(usuario_id={self.usuario_id}, examen_id={self.examen_id}, {status})>"


class OpcionPregunta(Base):
    __tablename__ = "opciones_pregunta"
    __table_args__ = (
        UniqueConstraint("pregunta_id", "clave", name="uq_opciones_pregunta_clave"),
    )

    id = Column(Integer, primary_key=True)
    pregunta_id = Column(Integer, ForeignKey("preguntas_examen.id", ondelete="CASCADE"),
                         nullable=False, index=True)
    clave = Column(String(100), nullable=False)
    texto = Column(Text, nullable=False)
    orden = Column(Integer, nullable=False, default=0)

    pregunta = relationship("PreguntaExamen", back_populates="opciones_rel")


class RespuestaExamen(Base):
    """Detalle de una respuesta de un intento. Conserva la respuesta correcta
    del momento; si la pregunta se borra, pregunta_id queda nulo."""
    __tablename__ = "respuestas_examen"
    __table_args__ = (
        UniqueConstraint("resultado_id", "pregunta_id", name="uq_respuestas_examen_resultado_pregunta"),
    )

    id = Column(Integer, primary_key=True)
    resultado_id = Column(Integer, ForeignKey("resultados_examenes.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    pregunta_id = Column(Integer, ForeignKey("preguntas_examen.id", ondelete="SET NULL"),
                         nullable=True, index=True)
    respuesta_usuario = Column(Text, nullable=True)
    respuesta_correcta = Column(Text, nullable=True)
    es_correcta = Column(Boolean, nullable=False, default=False)
    puntos_obtenidos = Column(Integer, nullable=False, default=0)
    puntos_maximos = Column(Integer, nullable=False, default=0)

    resultado = relationship("ResultadoExamen", back_populates="detalle_respuestas")
