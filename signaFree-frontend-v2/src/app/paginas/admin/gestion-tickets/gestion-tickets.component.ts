import { Component, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormBuilder, Validators } from '@angular/forms';
import { Subscription } from 'rxjs';

import {
  ESTADOS,
  EstadoTicket,
  Opcion,
  PRIORIDADES,
  SERVICIOS,
  TIPOS,
  TRANSICIONES,
  TicketAdminUpdate,
  TicketDetalle,
  TicketResumen,
  TicketKPIs,
  etiquetaDe,
} from '../../../modelos/ticket.modelo';
import { AutenticacionService } from '../../../servicios/autenticacion.service';
import { mensajeDeError, TicketServicio } from '../../../servicios/ticket.service';
import { AlertasService } from '../../../servicios/alertas.service';


@Component({
  selector: 'app-gestion-tickets',
  standalone: false,
  templateUrl: './gestion-tickets.component.html',
  styleUrl: './gestion-tickets.component.scss',
})
export class GestionTickets implements OnInit, OnDestroy {
  private readonly alertas = inject(AlertasService);
  private fb = inject(FormBuilder);
  private api = inject(TicketServicio);
  private auth = inject(AutenticacionService);

  tipos = TIPOS;
  servicios = SERVICIOS;
  estados = ESTADOS;
  prioridades = PRIORIDADES;

  tickets = signal<TicketResumen[]>([]);
  pagina = signal(1);
  porPagina = signal(10);
  total = signal(0);
  totalPaginas = signal(1);
  detalle = signal<TicketDetalle | null>(null);
  cargando = signal(false);
  error = signal('');
  aviso = signal('');
  kpis = signal<TicketKPIs | null>(null);
  /** Solo una petición de listado activa: al pedir otra página o filtro, la anterior se cancela. */
  private suscripcionListado?: Subscription;

  get yo() {
    return this.auth.usuarioActualValor;
  }

  transiciones = computed<Opcion[]>(() => {
    const actual = this.detalle();
    if (!actual) {
      return [];
    }
    return TRANSICIONES[actual.estado as EstadoTicket].map((e) => ({
      valor: e,
      etiqueta: etiquetaDe(ESTADOS, e),
    }));
  });

  responsableTexto = computed(() => {
    const d = this.detalle();
    if (!d || !d.asignado_a_id) {
      return 'Sin asignar';
    }
    const yo = this.yo;
    if (yo && d.asignado_a_id === yo.id) {
      return `${yo.nombre_usuario} (tú)`;
    }
    return `Usuario #${d.asignado_a_id}`;
  });

  esMio = computed(() => {
    const d = this.detalle();
    return !!d && !!this.yo && d.asignado_a_id === this.yo.id;
  });

  filtros = this.fb.nonNullable.group({
    estado: [''],
    servicio: [''],
    tipo: [''],
    q: [''],
  });

  edicion = this.fb.nonNullable.group({
    estado: [''],
    prioridad: ['media'],
    asignarme: [false],
  });

  comentario = this.fb.nonNullable.group({
    mensaje: ['', [Validators.required, Validators.minLength(2), Validators.maxLength(2000)]],
    es_interno: [false],
  });

  ngOnInit(): void {
    this.cargar();
    this.cargarKpis();
  }

  ngOnDestroy(): void {
    this.suscripcionListado?.unsubscribe();
  }

  cargarKpis(): void {
    this.api.kpisAdmin().subscribe({
      next: (datos) => this.kpis.set(datos),
      error: () => this.kpis.set(null),
    });
  }

  etiquetaEstado(valor: string): string {
    return etiquetaDe(ESTADOS, valor);
  }

  etiquetaServicio(valor: string): string {
    return etiquetaDe(SERVICIOS, valor);
  }

  cargar(): void {
    this.suscripcionListado?.unsubscribe();
    this.cargando.set(true);
    this.error.set('');
    this.suscripcionListado = this.api.listarAdmin({
      ...this.filtros.getRawValue(),
      pagina: this.pagina(),
      por_pagina: this.porPagina(),
    }).subscribe({
      next: (respuesta) => {
        // Si la página quedó fuera de rango (p. ej. tras eliminar el último ticket), vuelve a la última.
        if (respuesta.datos.length === 0 && respuesta.total > 0 && this.pagina() > 1) {
          this.pagina.set(respuesta.total_paginas);
          this.cargar();
          return;
        }
        this.tickets.set(respuesta.datos);
        this.total.set(respuesta.total);
        this.totalPaginas.set(respuesta.total_paginas);
        this.pagina.set(respuesta.pagina);
        this.porPagina.set(respuesta.por_pagina);
        this.cargando.set(false);
      },
      error: (err) => {
        this.error.set(mensajeDeError(err));
        this.cargando.set(false);
      },
    });
  }

  /** Búsqueda desde el formulario de filtros: siempre vuelve a la página 1. */
  buscar(): void {
    this.pagina.set(1);
    this.cargar();
  }

  cambiarPagina(pagina: number): void {
    this.pagina.set(pagina);
    this.cargar();
  }

  cambiarPorPagina(porPagina: number): void {
    this.porPagina.set(porPagina);
    this.pagina.set(1);
    this.cargar();
  }

  limpiarFiltros(): void {
    this.filtros.reset({ estado: '', servicio: '', tipo: '', q: '' });
    this.pagina.set(1);
    this.cargar();
  }

  abrir(id: number): void {
    this.aviso.set('');
    this.error.set('');
    this.api.detalleAdmin(id).subscribe({
      next: (d) => this.mostrar(d),
      error: (err) => this.error.set(mensajeDeError(err)),
    });
  }

  guardar(): void {
    const actual = this.detalle();
    if (!actual) {
      return;
    }
    const valores = this.edicion.getRawValue();
    const cambios: TicketAdminUpdate = {};

    if (valores.estado && valores.estado !== actual.estado) {
      cambios.estado = valores.estado;
    }
    if (valores.prioridad && valores.prioridad !== actual.prioridad) {
      cambios.prioridad = valores.prioridad;
    }

    const yo = this.yo;
    const asignarAMi =
      valores.asignarme || (valores.estado === 'asignada' && !actual.asignado_a_id);
    if (asignarAMi && yo && actual.asignado_a_id !== yo.id) {
      cambios.asignado_a_id = yo.id;
    }

    if (Object.keys(cambios).length === 0) {
      this.aviso.set('No hay cambios para guardar');
      return;
    }

    this.api.actualizarAdmin(actual.id, cambios).subscribe({
      next: (d) => {
        this.mostrar(d);
        this.aviso.set('Ticket actualizado');
        this.error.set('');
        this.cargar();
      },
      error: (err) => this.error.set(mensajeDeError(err)),
    });
  }

  responder(): void {
    const actual = this.detalle();
    if (!actual || this.comentario.invalid) {
      this.comentario.markAllAsTouched();
      return;
    }
    const { mensaje, es_interno } = this.comentario.getRawValue();
    this.api.comentarAdmin(actual.id, mensaje, es_interno).subscribe({
      next: () => {
        this.comentario.reset({ mensaje: '', es_interno: false });
        this.abrir(actual.id);
      },
      error: (err) => this.error.set(mensajeDeError(err)),
    });
  }

  private mostrar(d: TicketDetalle): void {
    this.detalle.set(d);
    this.edicion.reset({
      estado: '',
      prioridad: d.prioridad,
      asignarme: false,
    });
  }

  puedeEliminar = computed(() => {
    const d = this.detalle();
    return !!d && (d.estado === 'cerrada' || d.estado === 'descartada') && this.auth.esAdmin();
  });

  async eliminar(): Promise<void> {
    const actual = this.detalle();
    if (!actual) {
      return;
    }
    if (!await this.alertas.confirmar({ titulo: `¿Eliminar definitivamente el ticket ${actual.codigo}? Esta acción no se puede deshacer.`, peligro: true })) {
      return;
    }
    this.api.eliminarAdmin(actual.id).subscribe({
      next: () => {
        this.detalle.set(null);
        this.aviso.set('Ticket eliminado');
        this.error.set('');
        this.cargar();
      },
      error: (err) => this.error.set(mensajeDeError(err)),
    });
  }
}