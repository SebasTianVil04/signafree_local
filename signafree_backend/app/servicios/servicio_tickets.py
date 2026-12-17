from datetime import datetime
from typing import Optional, Set

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..modelos.ticket import TicketSoporte, TicketComentario
from ..modelos.usuario import Usuario
from ..esquemas.ticket_schemas import EstadoTicket

ESTADOS_OCULTOS_AL_SOLICITANTE: Set[str] = {"cuarentena", "descartada"}
ESTADOS_TERMINALES: Set[str] = {"cerrada", "descartada"}

TRANSICIONES = {
    "cuarentena": {"nueva", "descartada"},
    "nueva": {"en_revision", "asignada", "rechazada", "descartada"},
    "en_revision": {"aprobada", "asignada", "rechazada", "esperando_usuario"},
    "aprobada": {"asignada"},
    "asignada": {"en_atencion", "esperando_usuario"},
    "en_atencion": {"resuelta", "esperando_usuario"},
    "esperando_usuario": {"en_atencion", "cerrada"},
    "resuelta": {"cerrada", "en_atencion"},
    "rechazada": {"cerrada"},
    "cerrada": set(),
    "descartada": set(),
}

MAX_COMENTARIOS_SOLICITANTE = 30


MATRIZ_PRIORIDAD_P1P4 = {
    "bajo": {"baja": "P4", "media": "P4", "alta": "P3", "critica": "P3"},
    "medio": {"baja": "P4", "media": "P3", "alta": "P2", "critica": "P2"},
    "alto": {"baja": "P3", "media": "P2", "alta": "P1", "critica": "P1"},
    "critico": {"baja": "P3", "media": "P2", "alta": "P1", "critica": "P1"},
}

# Valores operativos propuestos; requieren confirmación del equipo.
SLA_PROPUESTOS = {
    "P1": (15, 240),
    "P2": (30, 480),
    "P3": (120, 1440),
    "P4": (480, 2880),
}


def calcular_prioridad_p1p4(impacto: str, urgencia: str) -> str:
    return MATRIZ_PRIORIDAD_P1P4.get(impacto, MATRIZ_PRIORIDAD_P1P4["bajo"]).get(urgencia, "P4")


def aplicar_sla_propuesto(ticket: TicketSoporte) -> None:
    if not ticket.prioridad_p1p4:
        return
    respuesta, resolucion = SLA_PROPUESTOS[ticket.prioridad_p1p4]
    if ticket.sla_respuesta_min is None:
        ticket.sla_respuesta_min = respuesta
    if ticket.sla_resolucion_min is None:
        ticket.sla_resolucion_min = resolucion


def ticket_cumple_sla(ticket: TicketSoporte) -> Optional[bool]:
    if not ticket.fecha_primera_respuesta or not ticket.fecha_creacion:
        return None
    respuesta_cumple = True
    if ticket.sla_respuesta_min is not None:
        respuesta_cumple = (ticket.fecha_primera_respuesta - ticket.fecha_creacion).total_seconds() <= ticket.sla_respuesta_min * 60

    if ticket.fecha_resolucion:
        resolucion_cumple = True
        if ticket.sla_resolucion_min is not None:
            resolucion_cumple = (ticket.fecha_resolucion - ticket.fecha_creacion).total_seconds() <= ticket.sla_resolucion_min * 60
        return respuesta_cumple and resolucion_cumple
    return respuesta_cumple


def crear_ticket(
    db: Session,
    *,
    nombre: str,
    email: str,
    tipo: str,
    servicio: str,
    asunto: str,
    descripcion: str,
    prioridad: str,
    origen: str,
    usuario_id: Optional[int],
    ip_hash: Optional[str],
    hash_contenido: Optional[str],
    puntaje_spam: int,
    en_cuarentena: bool,
) -> TicketSoporte:
    ticket = TicketSoporte(
        usuario_id=usuario_id,
        nombre=nombre,
        email=email,
        tipo=tipo,
        servicio=servicio,
        asunto=asunto,
        descripcion=descripcion,
        prioridad=prioridad,
        estado="cuarentena" if en_cuarentena else "nueva",
        origen=origen,
        puntaje_spam=puntaje_spam,
        ip_hash=ip_hash,
        hash_contenido=hash_contenido,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


def obtener_ticket_o_404(db: Session, ticket_id: int) -> TicketSoporte:
    ticket = db.query(TicketSoporte).filter(TicketSoporte.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket no encontrado")
    return ticket


def obtener_ticket_propio_o_404(db: Session, ticket_id: int, usuario: Usuario) -> TicketSoporte:
    ticket = (
        db.query(TicketSoporte)
        .filter(
            TicketSoporte.id == ticket_id,
            TicketSoporte.usuario_id == usuario.id,
            TicketSoporte.estado.notin_(ESTADOS_OCULTOS_AL_SOLICITANTE),
        )
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket no encontrado")
    return ticket


def agregar_comentario(
    db: Session,
    ticket: TicketSoporte,
    *,
    autor: Usuario,
    mensaje: str,
    es_soporte: bool,
    es_interno: bool,
) -> TicketComentario:
    if ticket.estado in ESTADOS_TERMINALES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El ticket ya está cerrado")

    if not es_soporte:
        total = (
            db.query(TicketComentario)
            .filter(TicketComentario.ticket_id == ticket.id, TicketComentario.es_soporte == False)
            .count()
        )
        if total >= MAX_COMENTARIOS_SOLICITANTE:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Se alcanzó el máximo de comentarios para este ticket",
            )

    comentario = TicketComentario(
        ticket_id=ticket.id,
        autor_id=autor.id,
        autor_nombre=autor.nombre_usuario,
        es_soporte=es_soporte,
        es_interno=es_interno and es_soporte,
        mensaje=mensaje,
    )
    db.add(comentario)

    if es_soporte and ticket.fecha_primera_respuesta is None:
        ticket.fecha_primera_respuesta = datetime.utcnow()

    if not es_soporte and ticket.estado == "esperando_usuario":
        ticket.estado = "en_atencion"

    ticket.fecha_actualizacion = datetime.utcnow()
    db.commit()
    db.refresh(comentario)
    return comentario


def actualizar_ticket_admin(
    db: Session,
    ticket: TicketSoporte,
    *,
    estado: Optional[EstadoTicket],
    prioridad: Optional[str],
    asignado_a_id: Optional[int],
    impacto: Optional[str] = None,
    urgencia: Optional[str] = None,
    prioridad_p1p4: Optional[str] = None,
    categoria_incidente: Optional[str] = None,
    fecha_escalamiento: Optional[datetime] = None,
    nivel_escalamiento: Optional[str] = None,
) -> TicketSoporte:
    if asignado_a_id is not None:
        asignado = db.query(Usuario).filter(Usuario.id == asignado_a_id, Usuario.activo == True).first()
        if not asignado:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El responsable no existe o está inactivo")
        ticket.asignado_a_id = asignado_a_id
        if ticket.prioridad_p1p4 in {"P1", "P2"} and ticket.fecha_escalamiento is None:
            ticket.fecha_escalamiento = datetime.utcnow()
            ticket.nivel_escalamiento = ticket.nivel_escalamiento or "nivel_1"

    if prioridad is not None:
        ticket.prioridad = prioridad

    if impacto is not None:
        ticket.impacto = impacto
    if urgencia is not None:
        ticket.urgencia = urgencia
    if prioridad_p1p4 is not None:
        ticket.prioridad_p1p4 = prioridad_p1p4
    if categoria_incidente is not None:
        ticket.categoria_incidente = categoria_incidente
    if fecha_escalamiento is not None:
        ticket.fecha_escalamiento = fecha_escalamiento
    if nivel_escalamiento is not None:
        ticket.nivel_escalamiento = nivel_escalamiento

    if ticket.impacto and ticket.urgencia and prioridad_p1p4 is None:
        ticket.prioridad_p1p4 = calcular_prioridad_p1p4(ticket.impacto, ticket.urgencia)
    aplicar_sla_propuesto(ticket)

    if estado is not None:
        nuevo = estado.value
        if nuevo != ticket.estado:
            if nuevo not in TRANSICIONES.get(ticket.estado, set()):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"No se puede pasar de '{ticket.estado}' a '{nuevo}'",
                )
            if nuevo == "asignada" and not ticket.asignado_a_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Debes indicar un responsable para asignar el ticket",
                )
            ticket.estado = nuevo
            if nuevo in ESTADOS_TERMINALES:
                ticket.fecha_cierre = datetime.utcnow()
                if nuevo == "cerrada" and ticket.fecha_resolucion is None:
                    ticket.fecha_resolucion = datetime.utcnow()

    ticket.fecha_actualizacion = datetime.utcnow()
    db.commit()
    db.refresh(ticket)
    return ticket

def eliminar_ticket(db: Session, ticket: TicketSoporte) -> None:
    if ticket.estado not in ESTADOS_TERMINALES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se pueden eliminar tickets cerrados o descartados",
        )
    db.query(TicketComentario).filter(TicketComentario.ticket_id == ticket.id).delete(synchronize_session=False)
    db.delete(ticket)
    db.commit()