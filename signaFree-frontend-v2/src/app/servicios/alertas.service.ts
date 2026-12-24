import { Injectable } from '@angular/core';
import Swal, { SweetAlertIcon, SweetAlertOptions, SweetAlertResult } from 'sweetalert2';

/**
 * Único punto de entrada para mostrar alertas, avisos y confirmaciones en el frontend.
 * Todo el código de la aplicación debe usar este servicio en lugar de alert(), confirm(),
 * prompt() o Swal.fire() directamente.
 */
export interface OpcionesConfirmacion {
  titulo: string;
  texto?: string;
  textoConfirmar?: string;
  textoCancelar?: string;
  icono?: SweetAlertIcon;
  peligro?: boolean;
}

export interface OpcionesTexto {
  titulo: string;
  texto?: string;
  placeholder?: string;
  textoConfirmar?: string;
  textoCancelar?: string;
  valorInicial?: string;
  validar?: (valor: string) => string | null;
}

@Injectable({
  providedIn: 'root'
})
export class AlertasService {
  /** Motivos de cierre de SweetAlert2, para comparar en los resultados de modal(). */
  readonly motivoCierre = Swal.DismissReason;

  private readonly toast = Swal.mixin({
    toast: true,
    position: 'top-end',
    showConfirmButton: false,
    timerProgressBar: true,
    timer: 3000,
    customClass: { popup: 'sz-toast' }
  });

  // Colores del diseño SeñaYa v2 (alineados con las clases sz-* de styles.scss)
  private readonly colorPrimario = '#1d4ed8';
  private readonly colorPeligro = '#b91c1c';
  private readonly colorCancelar = '#64748b';

  /** Clases CSS de SweetAlert2 con el estilo SeñaYa (definidas en styles.scss). */
  private readonly clases = {
    popup: 'sz-popup',
    title: 'sz-title',
    htmlContainer: 'sz-html',
    confirmButton: 'sz-confirm',
    cancelButton: 'sz-cancel'
  };

  // ---------- Toasts (mensajes breves que se cierran solos) ----------

  exito(mensaje: string, duracion = 3000): void {
    this.notificarToast('success', mensaje, duracion);
  }

  error(mensaje: string, duracion = 5000): void {
    this.notificarToast('error', mensaje, duracion);
  }

  advertencia(mensaje: string, duracion = 4000): void {
    this.notificarToast('warning', mensaje, duracion);
  }

  info(mensaje: string, duracion = 3000): void {
    this.notificarToast('info', mensaje, duracion);
  }

  // ---------- Modales (requieren que el usuario responda) ----------

  /** Aviso con botón Aceptar. Devuelve cuando el usuario lo cierra. */
  aviso(titulo: string, texto = '', icono: SweetAlertIcon = 'info'): Promise<SweetAlertResult> {
    return Swal.fire({
      title: titulo,
      text: texto,
      icon: icono,
      confirmButtonText: 'Aceptar',
      confirmButtonColor: this.colorPrimario,
      customClass: this.clases
    });
  }

  /** Confirmación Sí/No. Resuelve true solo si el usuario confirma. */
  async confirmar(opciones: OpcionesConfirmacion): Promise<boolean> {
    const resultado = await Swal.fire({
      title: opciones.titulo,
      html: this.aHtml(opciones.texto),
      icon: opciones.icono ?? (opciones.peligro ? 'warning' : 'question'),
      showCancelButton: true,
      reverseButtons: true,
      confirmButtonText: opciones.textoConfirmar ?? 'Confirmar',
      cancelButtonText: opciones.textoCancelar ?? 'Cancelar',
      confirmButtonColor: opciones.peligro ? this.colorPeligro : this.colorPrimario,
      cancelButtonColor: this.colorCancelar,
      customClass: this.clases
    });
    return resultado.isConfirmed;
  }

  /** Pide un texto. Resuelve el texto escrito o null si el usuario cancela. */
  async pedirTexto(opciones: OpcionesTexto): Promise<string | null> {
    const resultado = await Swal.fire({
      title: opciones.titulo,
      text: opciones.texto,
      input: 'text',
      inputValue: opciones.valorInicial ?? '',
      inputPlaceholder: opciones.placeholder,
      showCancelButton: true,
      confirmButtonText: opciones.textoConfirmar ?? 'Aceptar',
      cancelButtonText: opciones.textoCancelar ?? 'Cancelar',
      confirmButtonColor: this.colorPrimario,
      cancelButtonColor: this.colorCancelar,
      inputValidator: (valor: string) => opciones.validar?.(valor) ?? null,
      customClass: this.clases
    });
    return resultado.isConfirmed ? String(resultado.value ?? '') : null;
  }

  /**
   * Acceso a SweetAlert2 para diálogos con necesidades especiales (temporizadores,
   * HTML personalizado, selectores). Sigue siendo el mismo servicio de alertas.
   */
  modal(opciones: SweetAlertOptions): Promise<SweetAlertResult>;
  modal(titulo: string, texto?: string, icono?: SweetAlertIcon): Promise<SweetAlertResult>;
  modal(
    opcionesOTitulo: SweetAlertOptions | string,
    texto?: string,
    icono?: SweetAlertIcon
  ): Promise<SweetAlertResult> {
    return typeof opcionesOTitulo === 'string'
      ? Swal.fire(opcionesOTitulo, texto, icono)
      : Swal.fire(opcionesOTitulo);
  }

  private aHtml(texto?: string): string | undefined {
    if (!texto) return undefined;
    return texto
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/\n/g, '<br>');
  }

  private notificarToast(icono: SweetAlertIcon, mensaje: string, duracion: number): void {
    this.toast.fire({
      icon: icono,
      html: this.aHtml(mensaje),
      timer: duracion > 0 ? duracion : undefined
    });
  }
}
