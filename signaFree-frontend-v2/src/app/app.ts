import { Component, OnInit, OnDestroy, signal } from '@angular/core';
import { Subscription } from 'rxjs';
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

  constructor(
    private autenticacionService: AutenticacionService,
    private handDetectionService: HandDetectionService,
    private reconocimientoService: ReconocimientoService
  ) {}

  ngOnInit(): void {
    this.sesionSubscription = this.autenticacionService.usuarioActual.subscribe(usuario => {
      if (!usuario) return;
      this.precargarReconocimiento();
    });
  }

  ngOnDestroy(): void {
    this.sesionSubscription?.unsubscribe();
  }

  private precargarReconocimiento(): void {
    setTimeout(() => {
      this.handDetectionService.precargar().catch(() => { });
      this.reconocimientoService.cargarSenasUnaMano().subscribe({ error: () => { } });
      this.reconocimientoService.precalentarModelos().subscribe({ error: () => { } });
    }, 0);
  }
}
