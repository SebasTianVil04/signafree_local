import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { environment } from '../../environments/environment';
import type { RespuestaPaginada } from '../modelos/paginacion.model';
import {
  ContactoPublicoIn,
  FiltrosTicketsAdmin,
  TicketAdminUpdate,
  TicketCreado,
  TicketDetalle,
  TicketResumen,
  TicketUsuario,
  TicketUsuarioIn,
  TokenFormulario,
  TicketKPIs,
} from '../modelos/ticket.modelo';

const API = environment.apiUrl;

export function mensajeDeError(err: unknown): string {
  if (err instanceof HttpErrorResponse) {
    if (err.status === 0) {
      return 'No se pudo conectar con el servidor';
    }
    const cuerpo = err.error;
    if (cuerpo && typeof cuerpo.mensaje === 'string') {
      return cuerpo.mensaje;
    }
    if (cuerpo && Array.isArray(cuerpo.detail) && cuerpo.detail.length) {
      return cuerpo.detail
        .map((d: { msg?: string }) => String(d.msg ?? '').replace(/^Value error,\s*/, ''))
        .filter((m: string) => m)
        .join('. ');
    }
    if (cuerpo && typeof cuerpo.detail === 'string') {
      return cuerpo.detail;
    }
  }
  return 'Ocurrió un error inesperado';
}

@Injectable({ providedIn: 'root' })
export class TicketServicio {
  private http = inject(HttpClient);

  obtenerToken(): Observable<TokenFormulario> {
    return this.http.get<TokenFormulario>(`${API}/contacto/token`);
  }

  enviarContacto(datos: ContactoPublicoIn): Observable<TicketCreado> {
    return this.http.post<TicketCreado>(`${API}/contacto`, datos);
  }

  crearTicket(datos: TicketUsuarioIn): Observable<TicketCreado> {
    return this.http.post<TicketCreado>(`${API}/tickets`, datos);
  }

  misTickets(): Observable<TicketUsuario[]> {
    return this.http.get<TicketUsuario[]>(`${API}/tickets/mis`);
  }

  miTicket(id: number): Observable<TicketUsuario> {
    return this.http.get<TicketUsuario>(`${API}/tickets/mis/${id}`);
  }

  comentarMiTicket(id: number, mensaje: string): Observable<unknown> {
    return this.http.post(`${API}/tickets/mis/${id}/comentarios`, { mensaje });
  }

  confirmarCierre(id: number): Observable<unknown> {
    return this.http.post(`${API}/tickets/mis/${id}/confirmar-cierre`, {});
  }

  listarAdmin(filtros: FiltrosTicketsAdmin): Observable<RespuestaPaginada<TicketResumen>> {
    let params = new HttpParams();
    for (const [clave, valor] of Object.entries(filtros)) {
      if (valor) {
        params = params.set(clave, valor);
      }
    }
    return this.http.get<RespuestaPaginada<TicketResumen>>(`${API}/admin/tickets`, { params });
  }

  detalleAdmin(id: number): Observable<TicketDetalle> {
    return this.http.get<TicketDetalle>(`${API}/admin/tickets/${id}`);
  }

  kpisAdmin(desde?: string, hasta?: string): Observable<TicketKPIs> {
    let params = new HttpParams();
    if (desde) params = params.set('desde', desde);
    if (hasta) params = params.set('hasta', hasta);
    return this.http.get<TicketKPIs>(`${API}/admin/tickets/kpis`, { params });
  }

  actualizarAdmin(id: number, cambios: TicketAdminUpdate): Observable<TicketDetalle> {
    return this.http.patch<TicketDetalle>(`${API}/admin/tickets/${id}`, cambios);
  }

  comentarAdmin(id: number, mensaje: string, esInterno: boolean): Observable<unknown> {
    return this.http.post(`${API}/admin/tickets/${id}/comentarios`, {
      mensaje,
      es_interno: esInterno,
    });
  }

  eliminarAdmin(id: number): Observable<unknown> {
    return this.http.delete(`${API}/admin/tickets/${id}`);
  }
}