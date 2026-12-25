from fastapi import HTTPException
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from app.esquemas.respuestas import RespuestaLista
from app.utilidades.base_datos import obtener_bd
from app.utilidades.paginacion import (
    POR_PAGINA_DEFECTO,
    POR_PAGINA_MAXIMO,
    aplicar_paginacion,
    respuesta_paginada,
)
from app.dependencias.permisos import requiere_permiso
from app.modelos.usuario import Usuario
from app.modelos.ticket import TicketSoporte
from app.esquemas.ticket_schemas import (
    ComentarioIn,
    ComentarioOut,
    EstadoTicket,
    ServicioTicket,
    TicketAdminUpdate,
    TicketDetalleOut,
    TicketResumenOut,
    TipoTicket,
    TicketKPIsOut,
    TicketKPIItem,
)
from app.servicios.servicio_tickets import (
    ESTADOS_OCULTOS_AL_SOLICITANTE,
    actualizar_ticket_admin,
    agregar_comentario,
    eliminar_ticket,
    obtener_ticket_o_404,
)

router = APIRouter(prefix="/admin/tickets", tags=["Tickets Admin"])


@router.get("/kpis", response_model=TicketKPIsOut)
def kpis_tickets(
    desde: Optional[datetime] = None,
    hasta: Optional[datetime] = None,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.tickets.gestionar")),
    db: Session = Depends(obtener_bd),
):
    hasta = hasta or datetime.utcnow()
    desde = desde or (hasta - timedelta(days=30))
    if desde > hasta:
        raise HTTPException(
            status_code=400,
            detail="El parámetro 'desde' no puede ser posterior a 'hasta'.",
        )
    # Todo se calcula con agregados en PostgreSQL: no se cargan filas de tickets.
    ventana = (
        TicketSoporte.fecha_creacion >= desde,
        TicketSoporte.fecha_creacion <= hasta,
    )
    minutos_respuesta = func.date_part(
        "epoch", TicketSoporte.fecha_primera_respuesta - TicketSoporte.fecha_creacion
    ) / 60
    minutos_resolucion = func.date_part(
        "epoch", TicketSoporte.fecha_resolucion - TicketSoporte.fecha_creacion
    ) / 60
    # Mismo criterio que ticket_cumple_sla: sin SLA definido cuenta como cumplido.
    respuesta_ok = or_(
        TicketSoporte.sla_respuesta_min.is_(None),
        minutos_respuesta <= TicketSoporte.sla_respuesta_min,
    )
    resolucion_ok = or_(
        TicketSoporte.fecha_resolucion.is_(None),
        TicketSoporte.sla_resolucion_min.is_(None),
        minutos_resolucion <= TicketSoporte.sla_resolucion_min,
    )

    fila = db.query(
        func.count(TicketSoporte.id),
        func.avg(minutos_respuesta),
        func.avg(minutos_resolucion),
        func.count(TicketSoporte.fecha_primera_respuesta),
        func.sum(case((and_(TicketSoporte.fecha_primera_respuesta.isnot(None), respuesta_ok, resolucion_ok), 1), else_=0)),
    ).filter(*ventana).one()

    total, promedio_respuesta, promedio_resolucion, evaluables_sla, cumplidos_sla = fila

    def contar(columna, nombre_vacio: str = "sin_registrar"):
        """Conteo por valor con GROUP BY; NULL y cadena vacía cuentan como 'sin_registrar'."""
        clave = func.coalesce(func.nullif(columna, ""), nombre_vacio)
        filas = db.query(clave, func.count(TicketSoporte.id)).filter(*ventana).group_by(clave).all()
        return [TicketKPIItem(clave=str(c), cantidad=int(n)) for c, n in sorted(filas, key=lambda f: str(f[0]))]

    return TicketKPIsOut(
        desde=desde,
        hasta=hasta,
        total=int(total or 0),
        mtta_min=round(float(promedio_respuesta), 2) if promedio_respuesta is not None else None,
        mttr_min=round(float(promedio_resolucion), 2) if promedio_resolucion is not None else None,
        cumplimiento_sla_pct=(
            round(100 * int(cumplidos_sla or 0) / int(evaluables_sla), 2) if evaluables_sla else None
        ),
        por_prioridad=contar(TicketSoporte.prioridad_p1p4),
        por_estado=contar(TicketSoporte.estado),
        por_categoria=contar(TicketSoporte.categoria_incidente),
    )


@router.get("", response_model=RespuestaLista)
def listar_tickets_admin(
    estado: Optional[EstadoTicket] = None,
    servicio: Optional[ServicioTicket] = None,
    tipo: Optional[TipoTicket] = None,
    asignado_a_id: Optional[int] = Query(None, ge=1),
    q: Optional[str] = Query(None, max_length=100),
    pagina: int = Query(1, ge=1),
    por_pagina: int = Query(POR_PAGINA_DEFECTO, ge=1, le=POR_PAGINA_MAXIMO),
    usuario_actual: Usuario = Depends(requiere_permiso("admin.tickets.gestionar")),
    db: Session = Depends(obtener_bd),
):
    consulta = db.query(TicketSoporte)

    if estado:
        consulta = consulta.filter(TicketSoporte.estado == estado.value)
    else:
        consulta = consulta.filter(TicketSoporte.estado.notin_(ESTADOS_OCULTOS_AL_SOLICITANTE))

    if servicio:
        consulta = consulta.filter(TicketSoporte.servicio == servicio.value)
    if tipo:
        consulta = consulta.filter(TicketSoporte.tipo == tipo.value)
    if asignado_a_id:
        consulta = consulta.filter(TicketSoporte.asignado_a_id == asignado_a_id)
    if q and q.strip():
        patron = f"%{q.strip().replace('%', '').replace('_', '')}%"
        consulta = consulta.filter(
            or_(
                TicketSoporte.codigo.ilike(patron),
                TicketSoporte.email.ilike(patron),
                TicketSoporte.asunto.ilike(patron),
            )
        )

    total = consulta.count()
    tickets = aplicar_paginacion(
        consulta.order_by(TicketSoporte.fecha_creacion.desc(), TicketSoporte.id.desc()),
        pagina,
        por_pagina,
    ).all()

    return respuesta_paginada(
        mensaje=f"Se encontraron {total} tickets",
        datos=[TicketResumenOut.model_validate(ticket).model_dump(mode="json") for ticket in tickets],
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
    )


@router.get("/{ticket_id}", response_model=TicketDetalleOut)
def obtener_ticket_admin(
    ticket_id: int,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.tickets.gestionar")),
    db: Session = Depends(obtener_bd),
):
    return obtener_ticket_o_404(db, ticket_id)


@router.patch("/{ticket_id}", response_model=TicketDetalleOut)
def actualizar_ticket(
    ticket_id: int,
    datos: TicketAdminUpdate,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.tickets.gestionar")),
    db: Session = Depends(obtener_bd),
):
    ticket = obtener_ticket_o_404(db, ticket_id)
    return actualizar_ticket_admin(
        db,
        ticket,
        estado=datos.estado,
        prioridad=datos.prioridad.value if datos.prioridad else None,
        asignado_a_id=datos.asignado_a_id,
        impacto=datos.impacto.value if datos.impacto else None,
        urgencia=datos.urgencia.value if datos.urgencia else None,
        prioridad_p1p4=datos.prioridad_p1p4.value if datos.prioridad_p1p4 else None,
        categoria_incidente=datos.categoria_incidente.value if datos.categoria_incidente else None,
        fecha_escalamiento=datos.fecha_escalamiento,
        nivel_escalamiento=datos.nivel_escalamiento,
    )


@router.post("/{ticket_id}/comentarios", response_model=ComentarioOut, status_code=201)
def comentar_ticket_admin(
    ticket_id: int,
    datos: ComentarioIn,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.tickets.gestionar")),
    db: Session = Depends(obtener_bd),
):
    ticket = obtener_ticket_o_404(db, ticket_id)
    return agregar_comentario(
        db,
        ticket,
        autor=usuario_actual,
        mensaje=datos.mensaje,
        es_soporte=True,
        es_interno=datos.es_interno,
    )

@router.delete("/{ticket_id}", status_code=204)
def eliminar_ticket_admin(
    ticket_id: int,
    usuario_actual: Usuario = Depends(requiere_permiso("admin.tickets.gestionar")),
    db: Session = Depends(obtener_bd),
):
    if not usuario_actual.rol or usuario_actual.rol.codigo != "admin":
        raise HTTPException(status_code=403, detail="Solo el administrador puede eliminar tickets")
    ticket = obtener_ticket_o_404(db, ticket_id)
    eliminar_ticket(db, ticket)