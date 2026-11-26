import { Injectable } from '@angular/core';
import { BehaviorSubject, Subscription } from 'rxjs';
import { DatasetService, ProgresosEntrenamiento } from './dataset.service';

export interface ResultadoEntrenamiento {
  exito: boolean;
  nombre_modelo?: string;
  accuracy?: number;
  loss?: number;
  num_clases?: number;
  clases?: string[];
  epochs_entrenadas?: number;
  videos_asociados?: number;
  error?: string;
  modo?: string;
  advertencia?: string;
  modo_entrenamiento?: string;
  total_modelos?: number;
  modelos_exitosos?: number;
  resultados?: ResultadoEntrenamiento[];
  estado?: string;
  regresiones?: Array<{ clase: string; delta: number; acc_vieja?: number; acc_nueva?: number }>;
}

export interface EstadoEntrenamientoUI {
  entrenando: boolean;
  modeloActualEntrenando: string | null;
  modeloIndice: number;
  totalModelos: number;
  progresoActual: number;
  estadoEntrenamiento: string;
  epochActual: number;
  totalEpochs: number;
  accuracyActual: number;
  lossActual: number;
  trainAccuracyActual: number;
  trainLossActual: number;
  mensajeProgreso: string;
  tiempoTranscurrido: string;
  framesProcesados: number;
  totalFrames: number;
  numClases: number;
  clasesActuales: string[];
}

const ESTADO_INICIAL: EstadoEntrenamientoUI = {
  entrenando: false,
  modeloActualEntrenando: null,
  modeloIndice: 0,
  totalModelos: 0,
  progresoActual: 0,
  estadoEntrenamiento: 'preparando',
  epochActual: 0,
  totalEpochs: 0,
  accuracyActual: 0,
  lossActual: 0,
  trainAccuracyActual: 0,
  trainLossActual: 0,
  mensajeProgreso: '',
  tiempoTranscurrido: '0:00',
  framesProcesados: 0,
  totalFrames: 0,
  numClases: 0,
  clasesActuales: []
};

@Injectable({ providedIn: 'root' })
export class EntrenamientoEstadoService {
  private readonly estadoSubject = new BehaviorSubject<EstadoEntrenamientoUI>({ ...ESTADO_INICIAL });
  readonly estado$ = this.estadoSubject.asObservable();

  resultadoPendiente: ResultadoEntrenamiento | null = null;

  private suscripcionMonitoreo: Subscription | null = null;
  private intervaloTiempo: ReturnType<typeof setInterval> | null = null;
  private inicioEntrenamiento: number | null = null;

  private cola: string[] = [];
  private indiceActual = 0;
  private resultadosParciales: ResultadoEntrenamiento[] = [];
  private modoEntrenamiento = 'modelo_unico';
  private totalEpochsConfigurado = 0;
  private datasetServiceRef: DatasetService | null = null;
  private cerrandoModelo = false;
  private generacion = 0;

  get estadoActual(): EstadoEntrenamientoUI {
    return this.estadoSubject.value;
  }

  get enCurso(): boolean {
    return this.estadoActual.entrenando;
  }

  private patch(cambios: Partial<EstadoEntrenamientoUI>): void {
    this.estadoSubject.next({ ...this.estadoActual, ...cambios });
  }

  iniciarMonitoreo(
    nombres: string | string[],
    totalEpochs: number,
    datasetService: DatasetService,
    modo: string = 'modelo_unico'
  ): void {
    this.detenerMonitoreoInterno();
    this.generacion++;

    this.cola = Array.isArray(nombres) ? [...nombres] : [nombres];
    this.indiceActual = 0;
    this.resultadosParciales = [];
    this.resultadoPendiente = null;
    this.modoEntrenamiento = modo;
    this.totalEpochsConfigurado = totalEpochs;
    this.datasetServiceRef = datasetService;

    this.estadoSubject.next({ ...ESTADO_INICIAL, entrenando: true });

    this.inicioEntrenamiento = Date.now();
    this.intervaloTiempo = setInterval(() => this.actualizarTiempo(), 1000);

    this.monitorearActual();
  }

  consumirResultadoPendiente(): ResultadoEntrenamiento | null {
    const resultado = this.resultadoPendiente;
    this.resultadoPendiente = null;
    return resultado;
  }

  private monitorearActual(): void {
    const servicio = this.datasetServiceRef;
    const nombre = this.cola[this.indiceActual];

    if (!servicio || !nombre) {
      this.finalizarCola();
      return;
    }

    this.detenerSuscripcion();
    this.cerrandoModelo = false;

    this.estadoSubject.next({
      ...ESTADO_INICIAL,
      entrenando: true,
      modeloActualEntrenando: nombre,
      modeloIndice: this.indiceActual + 1,
      totalModelos: this.cola.length,
      totalEpochs: this.totalEpochsConfigurado,
      tiempoTranscurrido: this.estadoActual.tiempoTranscurrido
    });

    this.suscripcionMonitoreo = servicio.monitorearEntrenamiento(nombre).subscribe({
      next: progreso => this.procesarProgreso(progreso, nombre),
      error: () => this.cerrarModelo({
        exito: false,
        nombre_modelo: nombre,
        error: 'Error monitoreando entrenamiento'
      })
    });
  }

  private procesarProgreso(progreso: ProgresosEntrenamiento, nombreModelo: string): void {
    if (this.cerrandoModelo) return;
    const actual = this.estadoActual;
    this.patch({
      progresoActual: progreso.progreso || 0,
      estadoEntrenamiento: progreso.estado || 'preparando',
      mensajeProgreso: progreso.mensaje || 'Procesando...',
      accuracyActual: progreso.accuracy || 0,
      lossActual: progreso.loss || 0,
      trainAccuracyActual: progreso.train_accuracy || 0,
      trainLossActual: progreso.train_loss || 0,
      framesProcesados: progreso.frames_procesados || 0,
      totalFrames: progreso.total_frames || 0,
      numClases: progreso.num_clases || 0,
      clasesActuales: progreso.clases ? [...progreso.clases] : actual.clasesActuales,
      epochActual: progreso.epoch_actual ?? actual.epochActual,
      totalEpochs: progreso.total_epochs ?? actual.totalEpochs
    });

    if (progreso.estado === 'completado' || progreso.estado === 'completado_con_regresion') {
      this.cerrandoModelo = true;
      const generacion = this.generacion;
      setTimeout(() => {
        if (generacion !== this.generacion) return;
        this.cerrarModelo(this.resultadoExitoso(progreso, nombreModelo));
      }, 500);
    } else if (progreso.estado === 'error' || progreso.estado === 'timeout' || progreso.estado === 'inactivo') {
      this.cerrandoModelo = true;
      this.cerrarModelo({
        exito: false,
        nombre_modelo: nombreModelo,
        error: progreso.mensaje || 'Error en el entrenamiento',
        estado: progreso.estado
      });
    }
  }

  private resultadoExitoso(progreso: ProgresosEntrenamiento, nombreModelo: string): ResultadoEntrenamiento {
    return {
      exito: true,
      nombre_modelo: progreso.nombre_modelo || nombreModelo,
      accuracy: progreso.accuracy ?? 0,
      loss: progreso.loss ?? 0,
      num_clases: progreso.num_clases,
      clases: progreso.clases ? [...progreso.clases] : [],
      epochs_entrenadas: (progreso.epoch_actual ?? 0) > 0 ? progreso.epoch_actual : progreso.total_epochs,
      videos_asociados: progreso.total_videos,
      estado: progreso.estado,
      regresiones: progreso.regresiones,
      modo: 'produccion'
    };
  }

  private cerrarModelo(resultado: ResultadoEntrenamiento): void {
    this.resultadosParciales.push(resultado);

    if (this.indiceActual + 1 < this.cola.length) {
      this.indiceActual++;
      this.monitorearActual();
      return;
    }

    this.finalizarCola();
  }

  private finalizarCola(): void {
    const resultados = [...this.resultadosParciales];
    const exitosos = resultados.filter(r => r.exito).length;

    if (resultados.length <= 1) {
      this.resultadoPendiente = {
        ...(resultados[0] ?? { exito: false, error: 'No se pudo iniciar el monitoreo' }),
        modo_entrenamiento: this.modoEntrenamiento
      };
    } else {
      this.resultadoPendiente = {
        exito: exitosos > 0,
        modo_entrenamiento: this.modoEntrenamiento,
        total_modelos: resultados.length,
        modelos_exitosos: exitosos,
        resultados,
        error: exitosos === 0 ? 'Ningún modelo se entrenó correctamente' : undefined,
        advertencia: exitosos < resultados.length
          ? `${resultados.length - exitosos} de ${resultados.length} modelos fallaron`
          : undefined
      };
    }

    this.finalizar();
  }

  private finalizar(): void {
    this.detenerMonitoreoInterno();
    this.patch({ entrenando: false });
  }

  private detenerSuscripcion(): void {
    this.suscripcionMonitoreo?.unsubscribe();
    this.suscripcionMonitoreo = null;
  }

  private detenerMonitoreoInterno(): void {
    this.detenerSuscripcion();

    if (this.intervaloTiempo) {
      clearInterval(this.intervaloTiempo);
      this.intervaloTiempo = null;
    }
    this.inicioEntrenamiento = null;
  }

  private actualizarTiempo(): void {
    if (this.inicioEntrenamiento === null) return;

    const segundosTotales = Math.floor((Date.now() - this.inicioEntrenamiento) / 1000);
    const minutos = Math.floor(segundosTotales / 60);
    const segundos = segundosTotales % 60;

    this.patch({ tiempoTranscurrido: `${minutos}:${segundos.toString().padStart(2, '0')}` });
  }
}