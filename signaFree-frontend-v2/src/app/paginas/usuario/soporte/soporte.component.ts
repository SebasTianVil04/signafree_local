import { DatePipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

import {
  ESTADOS,
  PRIORIDADES,
  SERVICIOS,
  TIPOS,
  TicketUsuario,
  etiquetaDe,
} from '../../../modelos/ticket.modelo';
import { mensajeDeError, TicketServicio } from '../../../servicios/ticket.service';


@Component({
  selector: 'app-soporte',
  standalone: true,
  imports: [ReactiveFormsModule, DatePipe],
  templateUrl: './soporte.component.html',
  styleUrl: './soporte.component.scss',
})
export class Soporte implements OnInit {
  private fb = inject(FormBuilder);
  private api = inject(TicketServicio);

  tipos = TIPOS;
  servicios = SERVICIOS;
  prioridades = PRIORIDADES.filter((p) => p.valor !== 'critica');

  tickets = signal<TicketUsuario[]>([]);
  seleccionado = signal<TicketUsuario | null>(null);
  mostrarFormulario = signal(false);
  cargando = signal(false);
  enviando = signal(false);
  error = signal('');
  aviso = signal('');

  formulario = this.fb.nonNullable.group({
    tipo: ['incidencia', Validators.required],
    servicio: ['', Validators.required],
    asunto: ['', [Validators.required, Validators.minLength(5), Validators.maxLength(120)]],
    descripcion: ['', [Validators.required, Validators.minLength(20), Validators.maxLength(2000)]],
    prioridad: ['media', Validators.required],
  });

  comentario = this.fb.nonNullable.control('', [
    Validators.required,
    Validators.minLength(2),
    Validators.maxLength(2000),
  ]);

  ngOnInit(): void {
    this.cargar();
  }

  etiquetaServicio(valor: string): string {
    return etiquetaDe(SERVICIOS, valor);
  }

  etiquetaEstado(valor: string): string {
    return etiquetaDe(ESTADOS, valor);
  }

  etiquetaTipo(valor: string): string {
    return valor === 'incidencia' ? 'Incidencia' : 'Solicitud';
  }

  invalido(campo: string): boolean {
    const control = this.formulario.get(campo);
    return !!control && control.invalid && (control.touched || control.dirty);
  }

  cargar(): void {
    this.cargando.set(true);
    this.api.misTickets().subscribe({
      next: (lista) => {
        this.tickets.set(lista);
        this.cargando.set(false);
      },
      error: (err) => {
        this.error.set(mensajeDeError(err));
        this.cargando.set(false);
      },
    });
  }

  abrir(ticket: TicketUsuario): void {
    this.error.set('');
    this.aviso.set('');
    this.mostrarFormulario.set(false);
    this.api.miTicket(ticket.id).subscribe({
      next: (detalle) => this.seleccionado.set(detalle),
      error: (err) => this.error.set(mensajeDeError(err)),
    });
  }

  nuevo(): void {
    this.seleccionado.set(null);
    this.error.set('');
    this.aviso.set('');
    this.mostrarFormulario.set(true);
  }

  crear(): void {
    this.error.set('');
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    this.enviando.set(true);
    this.api.crearTicket(this.formulario.getRawValue()).subscribe({
      next: (respuesta) => {
        this.enviando.set(false);
        this.aviso.set(`Ticket registrado: ${respuesta.codigo}`);
        this.formulario.reset({ tipo: 'incidencia', servicio: '', prioridad: 'media' });
        this.mostrarFormulario.set(false);
        this.cargar();
      },
      error: (err) => {
        this.enviando.set(false);
        this.error.set(mensajeDeError(err));
      },
    });
  }

  comentar(): void {
    const actual = this.seleccionado();
    if (!actual || this.comentario.invalid) {
      this.comentario.markAsTouched();
      return;
    }
    this.api.comentarMiTicket(actual.id, this.comentario.value).subscribe({
      next: () => {
        this.comentario.reset('');
        this.abrir(actual);
        this.cargar();
      },
      error: (err) => this.error.set(mensajeDeError(err)),
    });
  }

  confirmarCierre(): void {
    const actual = this.seleccionado();
    if (!actual) {
      return;
    }
    this.api.confirmarCierre(actual.id).subscribe({
      next: () => {
        this.aviso.set('Ticket cerrado. ¡Gracias!');
        this.abrir(actual);
        this.cargar();
      },
      error: (err) => this.error.set(mensajeDeError(err)),
    });
  }

  puedeComentar(ticket: TicketUsuario): boolean {
    return ticket.estado !== 'cerrada' && ticket.estado !== 'descartada';
  }
}