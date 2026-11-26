import { Component, OnInit, OnDestroy, signal } from '@angular/core';
import { Subscription } from 'rxjs';
import { Notificacion, NotificacionesService } from './servicios/notificaciones.service';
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
  notificacion: Notificacion | null = null;
  private notificacionSubscription?: Subscription;
  private sesionSubscription?: Subscription;

  constructor(
    private notificacionesService: NotificacionesService,
    private autenticacionService: AutenticacionService,
    private handDetectionService: HandDetectionService,
    private reconocimientoService: ReconocimientoService
  ) {}

  ngOnInit(): void {
    this.notificacionSubscription = this.notificacionesService.notificacion$.subscribe(
      notif => {
        this.notificacion = notif;
        if (notif.duracion) {
          setTimeout(() => {
            this.cerrarNotificacion();
          }, notif.duracion);
        }
      }
    );

    this.sesionSubscription = this.autenticacionService.usuarioActual.subscribe(usuario => {
      if (!usuario) return;
      this.precargarReconocimiento();
    });
  }

  ngOnDestroy(): void {
    this.notificacionSubscription?.unsubscribe();
    this.sesionSubscription?.unsubscribe();
  }

  private precargarReconocimiento(): void {
    setTimeout(() => {
      this.handDetectionService.precargar().catch(() => { });
      this.reconocimientoService.cargarSenasUnaMano().subscribe({ error: () => { } });
      this.reconocimientoService.precalentarModelos().subscribe({ error: () => { } });
    }, 0);
  }

  cerrarNotificacion(): void {
    this.notificacion = null;
  }

  obtenerClaseNotificacion(): string {
    if (!this.notificacion) return '';
    const clases: Record<string, string> = {
      'exito': 'notificacion-exito',
      'error': 'notificacion-error',
      'advertencia': 'notificacion-advertencia',
      'info': 'notificacion-info'
    };
    return clases[this.notificacion.tipo] || '';
  }
}