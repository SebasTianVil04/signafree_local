import { Injectable } from '@angular/core';
import { BehaviorSubject, Observable, Subscription } from 'rxjs';
import { tap } from 'rxjs/operators';
import {
  DatasetService,
  EstadoCopias,
  ResultadoInicioCopias,
  RespuestaAPI,
  SolicitudCopias
} from './dataset.service';

const ESTADO_VACIO: EstadoCopias = {
  en_curso: false,
  total: 0,
  procesados: 0,
  videos_con_copias: 0,
  copias_generadas: 0,
  omitidos_keypoints_cliente: 0,
  omitidos_con_copias: 0,
  sin_archivo: [],
  sin_copias_validas: [],
  mensaje: '',
  fecha_inicio: null,
  fecha_fin: null,
  error_conexion: false,
  iniciado_en: null
};

interface ResumenPendiente {
  estado: EstadoCopias;
  mostrar: boolean;
}

@Injectable({ providedIn: 'root' })
export class CopiasEstadoService {
  private estadoSubject = new BehaviorSubject<EstadoCopias>({ ...ESTADO_VACIO });
  readonly estado$ = this.estadoSubject.asObservable();

  private suscripcion: Subscription | null = null;
  private resumenPendiente: ResumenPendiente | null = null;
  private iniciado = false;

  constructor(private datasetService: DatasetService) {
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', () => {
        if (!document.hidden && !this.suscripcion) {
          this.iniciado = false;
          this.reanudar();
        }
      });
    }
  }

  get enCurso(): boolean {
    return this.estadoSubject.value.en_curso;
  }

  get estadoActual(): EstadoCopias {
    return this.estadoSubject.value;
  }

  get hayResumenPendiente(): boolean {
    return this.resumenPendiente !== null;
  }

  iniciar(solicitud: SolicitudCopias): Observable<RespuestaAPI<ResultadoInicioCopias>> {
    return this.datasetService.generarCopiasAumentadas(solicitud).pipe(
      tap(respuesta => {
        if (respuesta.exito) {
          const total = respuesta.datos?.total_videos ?? 0;
          this.resumenPendiente = null;
          this.estadoSubject.next({
            ...ESTADO_VACIO,
            en_curso: true,
            total,
            mensaje: 'Iniciando generación de copias...',
            iniciado_en: new Date().toISOString()
          });
          this.iniciarMonitoreo();
        }
      })
    );
  }

  reanudar(): void {
    if (this.iniciado && this.enCurso) return;
    this.iniciado = true;
    this.datasetService.obtenerEstadoCopias().subscribe({
      next: estado => {
        if (estado.error_conexion) {
          this.iniciado = false;
          return;
        }
        if (estado.en_curso) {
          this.resumenPendiente = null;
        }
        this.estadoSubject.next(estado);
        if (estado.en_curso) {
          this.iniciarMonitoreo();
        }
      }
    });
  }

  consumirResumen(): ResumenPendiente | null {
    const resumen = this.resumenPendiente;
    this.resumenPendiente = null;
    return resumen;
  }

  esResumenValido(estado: EstadoCopias): boolean {
    if (estado.error_conexion) return true;
    if (estado.total > 0 || estado.procesados > 0 || estado.copias_generadas > 0) {
      return true;
    }
    return false;
  }

  private iniciarMonitoreo(): void {
    if (this.suscripcion) return;

    const inicio = Date.now();
    let vioEnCurso = false;

    this.suscripcion = this.datasetService.monitorearCopias().subscribe({
      next: estado => {
        if (estado.en_curso) {
          vioEnCurso = true;
        }

        const transcurrido = Date.now() - inicio;

        if (!estado.en_curso && !vioEnCurso && transcurrido < 6000) {
          this.estadoSubject.next({
            ...estado,
            en_curso: true,
            mensaje: estado.mensaje || 'Iniciando generación...'
          });
          return;
        }

        if (!estado.en_curso && !vioEnCurso && estado.total === 0
            && estado.procesados === 0 && estado.copias_generadas === 0
            && !estado.error_conexion && transcurrido < 12000) {
          this.estadoSubject.next({
            ...estado,
            en_curso: true,
            mensaje: 'Esperando proceso en el servidor...'
          });
          return;
        }

        if (!estado.en_curso && this.esResumenValido(estado)) {
          this.resumenPendiente = { estado, mostrar: true };
        } else if (!estado.en_curso) {
          this.resumenPendiente = null;
        }

        this.estadoSubject.next(estado);
      },
      error: () => {
        this.suscripcion = null;
      },
      complete: () => {
        this.suscripcion = null;
      }
    });
  }
}