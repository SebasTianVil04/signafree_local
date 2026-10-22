import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { SERVICIOS, TIPOS } from '../../modelos/ticket.modelo';
import { mensajeDeError, TicketServicio } from '../../servicios/ticket.service';


const TURNSTILE_SITE_KEY = '';

@Component({
  selector: 'app-contacto',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './contacto.component.html',
  styleUrl: './contacto.component.scss',
})
export class Contacto implements OnInit, OnDestroy {
  private fb = inject(FormBuilder);
  private api = inject(TicketServicio);

  tipos = TIPOS;
  servicios = SERVICIOS;

  enviando = signal(false);
  error = signal('');
  codigo = signal('');
  segundosEspera = signal(0);
  turnstileRequerido = signal(false);

  private token = '';
  private turnstileToken = '';
  private temporizador?: ReturnType<typeof setInterval>;

  formulario = this.fb.nonNullable.group({
    nombre: [
      '',
      [
        Validators.required,
        Validators.minLength(2),
        Validators.maxLength(80),
        Validators.pattern(/^\p{L}+(?:[ '.\-]\p{L}+)*$/u),
      ],
    ],
    email: ['', [Validators.required, Validators.email, Validators.maxLength(255)]],
    tipo: ['incidencia', Validators.required],
    servicio: ['', Validators.required],
    asunto: ['', [Validators.required, Validators.minLength(5), Validators.maxLength(120)]],
    descripcion: ['', [Validators.required, Validators.minLength(20), Validators.maxLength(2000)]],
    sitio_web: [''],
  });

  ngOnInit(): void {
    this.cargarToken();
  }

  ngOnDestroy(): void {
    clearInterval(this.temporizador);
  }

  invalido(campo: string): boolean {
    const control = this.formulario.get(campo);
    return !!control && control.invalid && (control.touched || control.dirty);
  }

  restantes(campo: string, maximo: number): number {
    return maximo - (this.formulario.get(campo)?.value?.length ?? 0);
  }

  enviar(): void {
    this.error.set('');
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    if (this.segundosEspera() > 0 || this.enviando()) {
      return;
    }
    if (this.turnstileRequerido() && !this.turnstileToken) {
      this.error.set('Completa la verificación de seguridad');
      return;
    }

    this.enviando.set(true);
    const valores = this.formulario.getRawValue();

    this.api
      .enviarContacto({
        ...valores,
        token_formulario: this.token,
        turnstile_token: this.turnstileToken || undefined,
      })
      .subscribe({
        next: (respuesta) => {
          this.enviando.set(false);
          this.codigo.set(respuesta.codigo);
          this.formulario.reset({ tipo: 'incidencia', servicio: '' });
        },
        error: (err) => {
          this.enviando.set(false);
          this.error.set(mensajeDeError(err));
          if (err?.status === 400 || err?.status === 409 || err?.status === 429) {
            this.cargarToken();
          }
        },
      });
  }

  nuevoMensaje(): void {
    this.codigo.set('');
    this.error.set('');
    this.cargarToken();
  }

  private cargarToken(): void {
    this.turnstileToken = '';
    this.api.obtenerToken().subscribe({
      next: (respuesta) => {
        this.token = respuesta.token;
        this.iniciarEspera(respuesta.espera_minima_segundos);
        this.turnstileRequerido.set(respuesta.turnstile_requerido);
        if (respuesta.turnstile_requerido) {
          setTimeout(() => this.cargarTurnstile());
        }
      },
      error: (err) => this.error.set(mensajeDeError(err)),
    });
  }

  private iniciarEspera(segundos: number): void {
    clearInterval(this.temporizador);
    this.segundosEspera.set(segundos);
    this.temporizador = setInterval(() => {
      const actual = this.segundosEspera();
      if (actual <= 1) {
        this.segundosEspera.set(0);
        clearInterval(this.temporizador);
      } else {
        this.segundosEspera.set(actual - 1);
      }
    }, 1000);
  }

  private cargarTurnstile(): void {
    if (!TURNSTILE_SITE_KEY) {
      this.error.set('El formulario requiere Turnstile pero falta configurar la clave del sitio');
      return;
    }
    const ventana = window as unknown as {
      turnstile?: { render: (selector: string, opciones: object) => void };
    };
    const dibujar = () =>
      ventana.turnstile?.render('#turnstile-contenedor', {
        sitekey: TURNSTILE_SITE_KEY,
        callback: (t: string) => (this.turnstileToken = t),
      });

    if (ventana.turnstile) {
      dibujar();
      return;
    }
    const script = document.createElement('script');
    script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
    script.async = true;
    script.onload = dibujar;
    document.head.appendChild(script);
  }
}