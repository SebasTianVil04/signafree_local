import { Component, OnInit, OnDestroy, signal } from '@angular/core';
import { NavigationEnd, Router } from '@angular/router';
import { Subscription, filter } from 'rxjs';
import { AutenticacionService } from './servicios/autenticacion.service';
import { HandDetectionService } from './servicios/hand-detection.service';
import { ReconocimientoService } from './servicios/reconocimiento.service';

@Component({
  selector: 'app-root',
  standalone: false,
  styleUrl: './app.scss',
  templateUrl: './app.html',
})
export class App implements OnInit, OnDestroy {
  protected readonly title = signal('signaFree-frontend-v2');
  private sesionSubscription?: Subscription;
  private navegacionSubscription?: Subscription;
  private urlActual: string;
  private precargaIniciada = false;

  constructor(
    private autenticacionService: AutenticacionService,
    private handDetectionService: HandDetectionService,
    private reconocimientoService: ReconocimientoService,
    private router: Router
  ) {
    this.urlActual = this.router.url;
  }

  /** Área de estudiante: todo lo que no es /admin. Aplica el lenguaje visual de usuario (ver sz-sistema.scss). */
  get areaUsuario(): boolean {
    const ruta = this.urlActual.split('?')[0].split('#')[0];
    return !ruta.startsWith('/admin');
  }

  /** Barra lateral de administración: solo para administradores y fuera de /admin (que ya tiene su propio layout). */
  get mostrarMenuAdmin(): boolean {
    const ruta = this.urlActual.split('?')[0].split('#')[0];
    return this.autenticacionService.esAdmin() && !ruta.startsWith('/admin');
  }

  ngOnInit(): void {
    this.navegacionSubscription = this.router.events
      .pipe(filter((evento): evento is NavigationEnd => evento instanceof NavigationEnd))
      .subscribe(evento => (this.urlActual = evento.urlAfterRedirects));

    this.sesionSubscription = this.autenticacionService.usuarioActual.subscribe(usuario => {
      if (!usuario) return;
      this.precargarReconocimiento();
    });
  }

  ngOnDestroy(): void {
    this.sesionSubscription?.unsubscribe();
    this.navegacionSubscription?.unsubscribe();
  }

  /** Se ejecuta una sola vez por carga de la app, aunque la sesión emita de nuevo. */
  private precargarReconocimiento(): void {
    if (this.precargaIniciada) return;
    this.precargaIniciada = true;
    setTimeout(() => {
      this.handDetectionService.precargar().catch(() => { });
      this.reconocimientoService.cargarSenasUnaMano().subscribe({ error: () => { } });
      this.reconocimientoService.precalentarModelos().subscribe({ error: () => { } });
    }, 0);
  }
}
