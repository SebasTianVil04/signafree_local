import { Injectable } from '@angular/core';
import { AlertasService } from './alertas.service';

/**
 * Fachada de compatibilidad: las llamadas existentes a mostrarExito/mostrarError/...
 * se muestran ahora a través de AlertasService (SweetAlert2).
 */
@Injectable({
  providedIn: 'root'
})
export class NotificacionesService {
  private static readonly PATRONES_TECNICOS: readonly RegExp[] = [
    /Http failure response/i,
    /https?:\/\/(localhost|127\.0\.0\.1)/i,
    /Network Error/i,
    /ERR_CONNECTION_REFUSED/i
  ];

  constructor(private alertas: AlertasService) {}

  mostrarExito(mensaje: string, duracion: number = 3000): void {
    if (!this.esValido(mensaje)) return;
    this.alertas.exito(mensaje, duracion);
  }

  mostrarError(mensaje: string, duracion: number = 5000): void {
    if (!this.esValido(mensaje) || this.esMensajeTecnico(mensaje)) return;
    this.alertas.error(mensaje, duracion);
  }

  mostrarAdvertencia(mensaje: string, duracion: number = 4000): void {
    if (!this.esValido(mensaje)) return;
    this.alertas.advertencia(mensaje, duracion);
  }

  mostrarInfo(mensaje: string, duracion: number = 3000): void {
    if (!this.esValido(mensaje)) return;
    this.alertas.info(mensaje, duracion);
  }

  private esValido(mensaje: string): boolean {
    return typeof mensaje === 'string' && mensaje.trim().length > 0;
  }

  private esMensajeTecnico(mensaje: string): boolean {
    return NotificacionesService.PATRONES_TECNICOS.some(patron => patron.test(mensaje));
  }
}
