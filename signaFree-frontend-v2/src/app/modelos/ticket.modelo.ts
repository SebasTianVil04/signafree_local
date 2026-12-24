export type TipoTicket = 'solicitud' | 'incidencia';

export type ServicioTicket =
    | 'acceso_cuenta'
    | 'aprendizaje'
    | 'practicas_camara'
    | 'examenes_progreso'
    | 'contenido_educativo'
    | 'reconocimiento_ia'
    | 'plataforma_datos';

export type PrioridadTicket = 'baja' | 'media' | 'alta' | 'critica';

export type EstadoTicket =
    | 'cuarentena'
    | 'nueva'
    | 'en_revision'
    | 'aprobada'
    | 'rechazada'
    | 'asignada'
    | 'en_atencion'
    | 'esperando_usuario'
    | 'resuelta'
    | 'cerrada'
    | 'descartada';

export interface Opcion {
    valor: string;
    etiqueta: string;
}

export const TIPOS: Opcion[] = [
    { valor: 'incidencia', etiqueta: 'Incidencia (algo dejó de funcionar)' },
    { valor: 'solicitud', etiqueta: 'Solicitud (pedido o cambio)' },
];

export const SERVICIOS: Opcion[] = [
    { valor: 'acceso_cuenta', etiqueta: 'Acceso y cuenta' },
    { valor: 'aprendizaje', etiqueta: 'Aprendizaje' },
    { valor: 'practicas_camara', etiqueta: 'Prácticas y cámara' },
    { valor: 'examenes_progreso', etiqueta: 'Exámenes y progreso' },
    { valor: 'contenido_educativo', etiqueta: 'Contenido educativo' },
    { valor: 'reconocimiento_ia', etiqueta: 'Reconocimiento y modelos de IA' },
    { valor: 'plataforma_datos', etiqueta: 'Plataforma y datos' },
];

export const PRIORIDADES: Opcion[] = [
    { valor: 'baja', etiqueta: 'Baja' },
    { valor: 'media', etiqueta: 'Media' },
    { valor: 'alta', etiqueta: 'Alta' },
    { valor: 'critica', etiqueta: 'Crítica' },
];

export const ESTADOS: Opcion[] = [
    { valor: 'cuarentena', etiqueta: 'Cuarentena (posible spam)' },
    { valor: 'nueva', etiqueta: 'Nueva' },
    { valor: 'en_revision', etiqueta: 'En revisión' },
    { valor: 'aprobada', etiqueta: 'Aprobada' },
    { valor: 'rechazada', etiqueta: 'Rechazada' },
    { valor: 'asignada', etiqueta: 'Asignada' },
    { valor: 'en_atencion', etiqueta: 'En atención' },
    { valor: 'esperando_usuario', etiqueta: 'Esperando al usuario' },
    { valor: 'resuelta', etiqueta: 'Resuelta' },
    { valor: 'cerrada', etiqueta: 'Cerrada' },
    { valor: 'descartada', etiqueta: 'Descartada' },
];

export const TRANSICIONES: Record<EstadoTicket, EstadoTicket[]> = {
    cuarentena: ['nueva', 'descartada'],
    nueva: ['en_revision', 'asignada', 'rechazada', 'descartada'],
    en_revision: ['aprobada', 'asignada', 'rechazada', 'esperando_usuario'],
    aprobada: ['asignada'],
    asignada: ['en_atencion', 'esperando_usuario'],
    en_atencion: ['resuelta', 'esperando_usuario'],
    esperando_usuario: ['en_atencion', 'cerrada'],
    resuelta: ['cerrada', 'en_atencion'],
    rechazada: ['cerrada'],
    cerrada: [],
    descartada: [],
};

export function etiquetaDe(lista: Opcion[], valor: string): string {
    return lista.find((o) => o.valor === valor)?.etiqueta ?? valor;
}

export interface TokenFormulario {
    token: string;
    espera_minima_segundos: number;
    turnstile_requerido: boolean;
}

export interface ContactoPublicoIn {
    nombre: string;
    email: string;
    tipo: string;
    servicio: string;
    asunto: string;
    descripcion: string;
    token_formulario: string;
    sitio_web?: string;
    turnstile_token?: string;
}

export interface TicketCreado {
    codigo: string;
    estado: string;
    mensaje: string;
}

export interface ComentarioPublico {
    autor_nombre: string;
    es_soporte: boolean;
    mensaje: string;
    fecha_creacion: string;
}

export interface ComentarioAdmin extends ComentarioPublico {
    id: number;
    es_interno: boolean;
}

export interface TicketUsuarioIn {
    tipo: string;
    servicio: string;
    asunto: string;
    descripcion: string;
    prioridad: string;
}

export interface TicketUsuario {
    id: number;
    codigo: string | null;
    tipo: string;
    servicio: string;
    asunto: string;
    descripcion: string;
    prioridad: string;
    estado: string;
    fecha_creacion: string;
    fecha_actualizacion: string;
    fecha_cierre: string | null;
    comentarios: ComentarioPublico[];
}

export interface TicketResumen {
    id: number;
    codigo: string | null;
    nombre: string;
    email: string;
    tipo: string;
    servicio: string;
    asunto: string;
    prioridad: string;
    estado: string;
    origen: string;
    puntaje_spam: number;
    asignado_a_id: number | null;
    fecha_creacion: string;
    fecha_actualizacion: string;
    impacto: string | null;
    urgencia: string | null;
    prioridad_p1p4: string | null;
    categoria_incidente: string | null;
    fecha_primera_respuesta: string | null;
    fecha_escalamiento: string | null;
    nivel_escalamiento: string | null;
    fecha_resolucion: string | null;
    sla_respuesta_min: number | null;
    sla_resolucion_min: number | null;
}

export interface TicketDetalle extends TicketResumen {
    usuario_id: number | null;
    descripcion: string;
    fecha_cierre: string | null;
    comentarios: ComentarioAdmin[];
}

export interface TicketAdminUpdate {
    estado?: string;
    prioridad?: string;
    asignado_a_id?: number;
    impacto?: string;
    urgencia?: string;
    prioridad_p1p4?: string;
    categoria_incidente?: string;
    nivel_escalamiento?: string;
}

export interface TicketKPIItem {
    clave: string;
    cantidad: number;
}

export interface TicketKPIs {
    desde: string;
    hasta: string;
    total: number;
    mtta_min: number | null;
    mttr_min: number | null;
    cumplimiento_sla_pct: number | null;
    por_prioridad: TicketKPIItem[];
    por_estado: TicketKPIItem[];
    por_categoria: TicketKPIItem[];
}

export interface FiltrosTicketsAdmin {
    estado?: string;
    servicio?: string;
    tipo?: string;
    q?: string;
    pagina?: number;
    por_pagina?: number;
}