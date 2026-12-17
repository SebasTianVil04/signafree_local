from datetime import datetime, timedelta

from app.modelos.ticket import TicketSoporte
from app.servicios.servicio_tickets import (
    calcular_prioridad_p1p4,
    aplicar_sla_propuesto,
    ticket_cumple_sla,
)


def test_calculo_prioridad_matriz():
    matriz_esperada = {
        "bajo": {"baja": "P4", "media": "P4", "alta": "P3", "critica": "P3"},
        "medio": {"baja": "P4", "media": "P3", "alta": "P2", "critica": "P2"},
        "alto": {"baja": "P3", "media": "P2", "alta": "P1", "critica": "P1"},
        "critico": {"baja": "P3", "media": "P2", "alta": "P1", "critica": "P1"},
    }

    for impacto, urgencias in matriz_esperada.items():
        for urgencia, prioridad in urgencias.items():
            assert calcular_prioridad_p1p4(impacto, urgencia) == prioridad


def test_tiempos_sla_y_resolucion():
    inicio = datetime.utcnow()
    ticket = TicketSoporte(
        nombre="Prueba",
        email="prueba@example.test",
        tipo="incidencia",
        servicio="plataforma_datos",
        asunto="Prueba SLA",
        descripcion="Descripción suficiente",
        prioridad="alta",
        prioridad_p1p4="P1",
        fecha_creacion=inicio,
        fecha_primera_respuesta=inicio + timedelta(minutes=10),
        fecha_resolucion=inicio + timedelta(minutes=200),
    )
    aplicar_sla_propuesto(ticket)

    assert ticket.sla_respuesta_min == 15
    assert ticket.sla_resolucion_min == 240
    assert ticket_cumple_sla(ticket) is True


def test_ticket_antiguo_sin_campos_nuevos():
    ticket = TicketSoporte(
        nombre="Legado",
        email="legado@example.test",
        tipo="incidencia",
        servicio="aprendizaje",
        asunto="Ticket antiguo",
        descripcion="Sin campos ITIL",
        prioridad="media",
        fecha_creacion=datetime.utcnow(),
    )

    assert ticket.impacto is None
    assert ticket.urgencia is None
    assert ticket.prioridad_p1p4 is None
    assert ticket.fecha_primera_respuesta is None
    assert ticket.fecha_resolucion is None
    assert ticket_cumple_sla(ticket) is None
