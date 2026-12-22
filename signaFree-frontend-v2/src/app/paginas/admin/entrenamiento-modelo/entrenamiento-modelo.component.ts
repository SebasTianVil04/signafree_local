import { ChangeDetectorRef, Component, OnInit, OnDestroy, NgZone, effect, inject } from '@angular/core';
import { injectQuery, injectQueryClient } from '@tanstack/angular-query-experimental';
import { AdminService, ModeloIA, ConfiguracionEnsemble } from '../../../servicios/admin.service';
import { of, firstValueFrom } from 'rxjs';
import { catchError, timeout } from 'rxjs/operators';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { Categoria, CategoriaService } from '../../../servicios/categoria.service';
import { CategoriaDataset, DatasetService, EstadisticasDataset, EstadoCopias, ModoEntrenamiento, ResultadoValidacionModelo } from '../../../servicios/dataset.service';
import { EntrenamientoEstadoService, ResultadoEntrenamiento } from '../../../servicios/entrenamiento-estado.service';
import { CopiasEstadoService } from '../../../servicios/copias-estado.service';
import { AlertasService } from '../../../servicios/alertas.service';

export type SeccionEntrenamiento = 'resumen' | 'subir' | 'cargar-modelo' | 'entrenar' | 'asignaciones' | 'modelos';

export interface ModeloEnsembleVista {
  nombre: string;
  peso: number;
  accuracy: number;
}

export interface VideoCarpeta {
  archivo: File;
  sena: string;
  categoriaId: number;
  categoriaNombre: string;
  ruta: string;
}

export interface ResumenCarpeta {
  categoria: string;
  sena: string;
  total: number;
}

export interface ArchivoPool {
  archivo: File;
  ruta: string;
}

const QK_CATEGORIAS = ['categorias'] as const;
const QK_ESTADISTICAS = ['estadisticas'] as const;
const QK_MODELOS = ['modelos'] as const;
const QK_ENSEMBLE = ['ensemble'] as const;
const QK_CATEGORIAS_CON_MODELOS = ['categoriasConModelos'] as const;

const STALE_CATEGORIAS = 5 * 60 * 1000;
const STALE_ESTADISTICAS = 30 * 1000;
const STALE_MODELOS = 30 * 1000;
const STALE_ENSEMBLE = 30 * 1000;
const STALE_CATEGORIAS_CON_MODELOS = 30 * 1000;

@Component({
  selector: 'app-entrenamiento-modelo',
  templateUrl: './entrenamiento-modelo.component.html',
  styleUrls: ['./entrenamiento-modelo.component.scss'],
  standalone: false
})
export class EntrenamientoModeloComponent implements OnInit, OnDestroy {
  private readonly alertas = inject(AlertasService);
  accionEnCurso = false;
  error: string | null = null;
  mensaje: string | null = null;

  seccionActiva: SeccionEntrenamiento = 'resumen';

  modelosDisponibles: ModeloIA[] = [];
  categoriasConModelos: Categoria[] = [];
  asignacionesModelo: Map<number, number> = new Map();
  mostrarModalAsignacion = false;

  clasesFaltantes: Map<number, number> = new Map();

  estadisticas: EstadisticasDataset | null = null;
  categorias: CategoriaDataset[] = [];
  modelos: ModeloIA[] = [];

  configuracion = {
    nombre_modelo: '',
    categoria_ids: [] as number[],
    epochs: 50,
    modo_entrenamiento: 'multi_modelo' as ModoEntrenamiento
  };

  archivosSeleccionados: File[] = [];
  categoriaSeleccionada: number | null = null;
  senaSeleccionada = '';

  generarCopiasAlSubir = true;
  copiasPorVideo = 3;
  sobrescribirCopias = false;
  categoriaCopias: number | null = null;
  senaCopias = '';
  generandoCopias = false;
  estadoCopias: EstadoCopias | null = null;

  modoSubida: 'carpeta' | 'individual' = 'carpeta';
  videosCarpeta: VideoCarpeta[] = [];
  omitidosCarpeta: string[] = [];
  erroresCarpeta: string[] = [];
  subiendoCarpeta = false;
  progresoCarpeta = { total: 0, hechos: 0, ok: 0, error: 0 };
  arrastrando = false;
  private poolCarpeta: ArchivoPool[] = [];
  private readonly CONCURRENCIA_CARPETA = 2;

  archivoModeloSeleccionado: File | null = null;
  nombreModeloCarga = '';
  descripcionModeloCarga = '';
  clasesModeloCarga = '';
  clasesDetectadas: string[] = [];
  validandoModelo = false;
  cargandoModelo = false;
  resultadoValidacion: ResultadoValidacionModelo | null = null;

  datosClases: number[] = [];
  etiquetasClases: string[] = [];

  modoEnsemble = false;
  modelosSeleccionadosEnsemble: string[] = [];
  pesosEnsemble: { [key: string]: number } = {};
  configurandoEnsemble = false;
  configuracionEnsemble: ConfiguracionEnsemble | null = null;
  entrenando = false;
  modeloActualEntrenando: string | null = null;
  progresoActual = 0;
  estadoEntrenamiento = 'preparando';
  epochActual = 0;
  totalEpochs = 0;
  accuracyActual = 0;
  lossActual = 0;
  trainAccuracyActual = 0;
  trainLossActual = 0;
  mensajeProgreso = '';
  tiempoTranscurrido = '0:00';
  framesProcesados = 0;
  totalFrames = 0;
  numClases = 0;
  clasesActuales: string[] = [];

  descargandoModelo: string | null = null;

  private entrenandoAnterior = false;
  private readonly TIMEOUT_MS = 10000;
  private readonly destroy$ = new Subject<void>();

  private queryClient = injectQueryClient();

  private categoriasQuery = injectQuery(() => ({
    queryKey: QK_CATEGORIAS,
    queryFn: () => firstValueFrom(
      this.datasetService.obtenerCategorias(true).pipe(
        timeout(this.TIMEOUT_MS),
        catchError(() => of({ exito: false, datos: [] as CategoriaDataset[], mensaje: 'Error' }))
      )
    ),
    staleTime: STALE_CATEGORIAS
  }));

  private estadisticasQuery = injectQuery(() => ({
    queryKey: QK_ESTADISTICAS,
    queryFn: () => firstValueFrom(
      this.datasetService.obtenerEstadisticas(true).pipe(
        timeout(this.TIMEOUT_MS),
        catchError(() => of({ exito: false, datos: null as EstadisticasDataset | null, mensaje: 'Error' }))
      )
    ),
    staleTime: STALE_ESTADISTICAS
  }));

  private modelosQuery = injectQuery(() => ({
    queryKey: QK_MODELOS,
    queryFn: () => firstValueFrom(
      this.adminService.listarModelos().pipe(
        timeout(this.TIMEOUT_MS),
        catchError(() => of({ exito: false, datos: [] as ModeloIA[], mensaje: 'Error' }))
      )
    ),
    staleTime: STALE_MODELOS
  }));

  private ensembleQuery = injectQuery(() => ({
    queryKey: QK_ENSEMBLE,
    queryFn: () => firstValueFrom(
      this.adminService.obtenerConfiguracionEnsemble().pipe(
        timeout(this.TIMEOUT_MS),
        catchError(() => of({ exito: false, datos: null as ConfiguracionEnsemble | null, mensaje: 'Error' }))
      )
    ),
    staleTime: STALE_ENSEMBLE
  }));

  private categoriasConModelosQuery = injectQuery(() => ({
    queryKey: QK_CATEGORIAS_CON_MODELOS,
    queryFn: () => firstValueFrom(
      this.categoriaService.listarCategoriasConModelos().pipe(
        timeout(this.TIMEOUT_MS),
        catchError(() => of({ exito: false, datos: [] as Categoria[], mensaje: 'Error' }))
      )
    ),
    staleTime: STALE_CATEGORIAS_CON_MODELOS
  }));

  constructor(
    private adminService: AdminService,
    private datasetService: DatasetService,
    private categoriaService: CategoriaService,
    private entrenamientoEstado: EntrenamientoEstadoService,
    private copiasEstado: CopiasEstadoService,
    private ngZone: NgZone,
    private cdr: ChangeDetectorRef
  ) {
    // Los datos de TanStack llegan a campos planos: sin avisar a Angular la vista no se
    // redibuja hasta el siguiente evento del usuario. Por eso cada copia termina en refrescarVista().
    effect(() => {
      const res = this.categoriasQuery.data();
      if (res?.exito && res.datos) {
        this.categorias = [...res.datos];
        this.cargarClasesFaltantes();
        this.refrescarVista();
      }
    });

    effect(() => {
      const res = this.estadisticasQuery.data();
      if (res?.exito && res.datos) {
        this.estadisticas = { ...res.datos };
        this.prepararDatosGraficos();
        this.refrescarVista();
      }
    });

    effect(() => {
      const res = this.modelosQuery.data();
      if (res?.exito && res.datos) {
        this.modelos = this.mapearModelos(res.datos);
        this.modelosDisponibles = [...this.modelos];
        this.refrescarVista();
      }
    });

    effect(() => {
      const res = this.ensembleQuery.data();
      if (res?.exito && res.datos) {
        this.configuracionEnsemble = { ...res.datos };
        this.refrescarVista();
      }
    });

    effect(() => {
      const res = this.categoriasConModelosQuery.data();
      if (res?.exito && res.datos) {
        this.categoriasConModelos = this.mapearCategoriasConModelos(res.datos);
        this.refrescarVista();
      }
    });

    effect(() => {
      const huboFallos = this.categoriasQuery.isError()
        || this.estadisticasQuery.isError()
        || this.modelosQuery.isError()
        || this.ensembleQuery.isError()
        || this.categoriasConModelosQuery.isError();
      if (huboFallos && !this.cargando) {
        this.mostrarError('No se pudieron cargar algunos datos. Intenta de nuevo.');
      }
    });

    this.copiasEstado.estado$
      .pipe(takeUntil(this.destroy$))
      .subscribe(estado => {
        const estabaEnCurso = this.generandoCopias;
        this.generandoCopias = estado.en_curso;
        this.estadoCopias = estado;

        if (estabaEnCurso && !estado.en_curso && this.copiasEstado.hayResumenPendiente) {
          const resumen = this.copiasEstado.consumirResumen();
          if (resumen && this.copiasEstado.esResumenValido(resumen.estado)) {
            this.finalizarCopias(resumen.estado, resumen.mostrar);
          }
        }
        this.refrescarVista();
      });
  }

  // Redibuja la vista dentro de la zona de Angular (mismo patrón que el navbar).
  private refrescarVista(): void {
    this.ngZone.run(() => this.cdr.markForCheck());
  }

  get cargando(): boolean {
    return this.accionEnCurso
      || this.categoriasQuery.isPending()
      || this.estadisticasQuery.isPending()
      || this.modelosQuery.isPending()
      || this.ensembleQuery.isPending()
      || this.categoriasConModelosQuery.isPending();
  }

  // La tabla de asignación solo espera a sus datos; no bloquea por acciones en curso ni por ensemble.
  get cargandoTabla(): boolean {
    return this.categoriasQuery.isPending() || this.categoriasConModelosQuery.isPending();
  }

  ngOnInit(): void {
    this.suscribirEstadoEntrenamiento();
    this.copiasEstado.reanudar();

    if (!this.copiasEstado.hayResumenPendiente) return;
    const resumen = this.copiasEstado.consumirResumen();
    if (resumen) {
      this.finalizarCopias(resumen.estado, resumen.mostrar);
    }
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  cambiarSeccion(seccion: SeccionEntrenamiento): void {
    this.seccionActiva = seccion;
  }

  private mostrarMensajeTemporal(mensaje: string, duracionMs = 4000): void {
    this.mensaje = mensaje;
    this.refrescarVista();
    setTimeout(() => {
      if (this.mensaje === mensaje) {
        this.mensaje = null;
        this.refrescarVista();
      }
    }, duracionMs);
  }

  // Una sola petición para todas las categorías (antes: una por categoría).
  private cargarClasesFaltantes(): void {
    this.datasetService.obtenerClasesFaltantesTodas().subscribe({
      next: (res) => {
        const mapa = res.exito && res.datos ? res.datos.faltantes_por_categoria : {};
        const nuevo = new Map<number, number>();
        for (const [id, cantidad] of Object.entries(mapa ?? {})) {
          if (cantidad > 0) nuevo.set(Number(id), cantidad);
        }
        this.clasesFaltantes = nuevo;
        this.refrescarVista();
      },
      error: () => {
        this.clasesFaltantes = new Map<number, number>();
        this.refrescarVista();
      }
    });
  }

  private suscribirEstadoEntrenamiento(): void {
    this.entrenamientoEstado.estado$
      .pipe(takeUntil(this.destroy$))
      .subscribe(estado => {
        this.entrenando = estado.entrenando;
        this.modeloActualEntrenando = estado.modeloActualEntrenando;
        this.progresoActual = estado.progresoActual;
        this.estadoEntrenamiento = estado.estadoEntrenamiento;
        this.epochActual = estado.epochActual;
        this.totalEpochs = estado.totalEpochs;
        this.accuracyActual = estado.accuracyActual;
        this.lossActual = estado.lossActual;
        this.trainAccuracyActual = estado.trainAccuracyActual;
        this.trainLossActual = estado.trainLossActual;
        this.mensajeProgreso = estado.mensajeProgreso;
        this.tiempoTranscurrido = estado.tiempoTranscurrido;
        this.framesProcesados = estado.framesProcesados;
        this.totalFrames = estado.totalFrames;
        this.numClases = estado.numClases;
        this.clasesActuales = estado.clasesActuales;

        if (this.entrenandoAnterior && !estado.entrenando) {
          this.manejarFinDeEntrenamiento();
        }
        this.entrenandoAnterior = estado.entrenando;
        this.refrescarVista();
      });

    if (!this.entrenamientoEstado.enCurso && this.entrenamientoEstado.resultadoPendiente) {
      this.manejarFinDeEntrenamiento();
    }
  }

  private manejarFinDeEntrenamiento(): void {
    const resultado = this.entrenamientoEstado.consumirResultadoPendiente();
    this.resetearConfiguracionEntrenamiento();
    this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
    this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS_CON_MODELOS });
    this.cargarClasesFaltantes();
    this.mensaje = null;

    if (!resultado) return;

    const lista = resultado.resultados && resultado.resultados.length > 0
      ? resultado.resultados
      : [resultado];

    void this.procesarResultados(lista);
  }

  private tieneRegresion(resultado: ResultadoEntrenamiento): boolean {
    return resultado.estado === 'completado_con_regresion'
      && !!resultado.regresiones
      && resultado.regresiones.length > 0;
  }

  private async procesarResultados(lista: ResultadoEntrenamiento[]): Promise<void> {
    if (lista.length === 1) {
      const unico = lista[0];

      if (this.tieneRegresion(unico)) {
        await this.mostrarModalRegresion(unico);
        return;
      }

      if (unico.exito) {
        setTimeout(() => {
          this.alertas.modal({
            icon: 'success',
            title: '¡Entrenamiento Completado!',
            html: `
              <div style="text-align: left; padding: 15px;">
                <p style="margin: 10px 0;"><strong>Modelo:</strong> ${this.escaparHtml(unico.nombre_modelo ?? '')}</p>
                <p style="margin: 10px 0;"><strong>Accuracy:</strong> ${((unico.accuracy || 0) * 100).toFixed(2)}%</p>
                <p style="margin: 10px 0;"><strong>Épocas:</strong> ${unico.epochs_entrenadas}</p>
                <p style="margin: 10px 0;"><strong>Clases:</strong> ${unico.num_clases}</p>
              </div>
            `,
            confirmButtonColor: '#28a745',
            confirmButtonText: 'Aceptar',
            allowOutsideClick: false,
            width: '500px'
          });
        }, 200);
      } else {
        this.mostrarError(unico.error || 'Error en el entrenamiento');
      }
      return;
    }

    for (const item of lista.filter(r => this.tieneRegresion(r))) {
      await this.mostrarModalRegresion(item);
    }

    const activados = lista.filter(r => r.exito && !this.tieneRegresion(r));
    const mantenidos = lista.filter(r => this.tieneRegresion(r));
    const fallidos = lista.filter(r => !r.exito);

    const detalles: string[] = [
      ...activados.map(r => `${r.nombre_modelo}: activado (${((r.accuracy || 0) * 100).toFixed(2)}%)`),
      ...mantenidos.map(r => `${r.nombre_modelo}: no superó al modelo anterior, se mantiene el anterior`),
      ...fallidos.map(r => `${r.nombre_modelo}: ${r.error || 'error en el entrenamiento'}`)
    ];

    const icono: 'success' | 'warning' | 'error' = activados.length === 0
      ? 'error'
      : mantenidos.length > 0 || fallidos.length > 0
        ? 'warning'
        : 'success';

    this.mostrarResumen(
      icono,
      'Entrenamiento por categoría finalizado',
      `${activados.length} de ${lista.length} modelos activados.`,
      detalles
    );
  }

  private async mostrarModalRegresion(resultado: any): Promise<void> {
    const detalle = resultado.regresiones.map((r: any) => `<li style="margin-bottom: 5px;">${this.escaparHtml(r.clase)}: <strong style="color: #dc3545;">${((r.delta) * 100).toFixed(2)}%</strong></li>`).join('');

    const { value: razon } = await this.alertas.modal({
      icon: 'warning',
      title: 'Regresión Detectada',
      html: `
        <div style="text-align: left;">
          <p>El modelo <strong>${this.escaparHtml(resultado.nombre_modelo ?? '')}</strong> tiene <strong>peor precisión</strong> en las siguientes clases y <strong>NO</strong> ha sido activado:</p>
          <ul style="color: #333; margin: 15px 0; padding-left: 20px;">${detalle}</ul>
          <p>¿Deseas activarlo de todas formas? <br><small class="texto-suave">Esto sobrescribirá el modelo actual.</small></p>
        </div>
      `,
      input: 'text',
      inputPlaceholder: 'Escribe la razón (mínimo 10 caracteres)',
      inputValidator: (value) => {
        if (!value || value.length < 10) {
          return 'Debes escribir una razón válida de al menos 10 caracteres';
        }
        return null;
      },
      showCancelButton: true,
      confirmButtonText: 'Activar forzado',
      cancelButtonText: 'Mantener anterior',
      confirmButtonColor: '#dc3545',
      cancelButtonColor: '#6c757d',
      allowOutsideClick: false
    });

    if (razon) {
      this.accionEnCurso = true;
      this.adminService.activarModeloForzado(resultado.nombre_modelo!, razon).subscribe({
        next: (res) => {
          this.accionEnCurso = false;
          if (res.exito) {
            this.mostrarExito(res.mensaje);
            this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
            this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS_CON_MODELOS });
          } else {
            this.mostrarError(res.mensaje);
          }
        },
        error: () => {
          this.accionEnCurso = false;
          this.mostrarError('Error al forzar la activación del modelo');
        }
      });
    }
  }

  private resetearConfiguracionEntrenamiento(): void {
    this.configuracion = {
      nombre_modelo: '',
      categoria_ids: [],
      epochs: 50,
      modo_entrenamiento: 'multi_modelo'
    };
  }

  cargarDatos(): void {
    this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS });
    this.queryClient.invalidateQueries({ queryKey: QK_ESTADISTICAS });
    this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
    this.queryClient.invalidateQueries({ queryKey: QK_ENSEMBLE });
    this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS_CON_MODELOS });
  }

  forzarActualizacionCompleta(): void {
    this.cargarDatos();
  }

  private mapearModelos(datos: ModeloIA[]): ModeloIA[] {
    return [...datos].map((m: ModeloIA) => ({
      ...m,
      accuracy_porcentaje: m.accuracy ? `${(m.accuracy * 100).toFixed(2)}%` : 'N/A',
      calidad: this.obtenerCalidadModelo(m.accuracy),
      estado_texto: m.activo ? 'Activo' : 'Inactivo'
    }));
  }

  private mapearCategoriasConModelos(datos: Categoria[]): Categoria[] {
    return [...datos].map(categoria => ({
      ...categoria,
      modelo_nombre: categoria.modelo_nombre || undefined,
      modelo_activo: categoria.modelo_activo || false,
      modelo_accuracy: categoria.modelo_accuracy || 0,
      tiene_modelo: categoria.tiene_modelo || false
    }));
  }

  private mostrarExito(mensaje: string): void {
    this.alertas.modal({
      icon: 'success',
      title: '¡Éxito!',
      text: mensaje,
      confirmButtonColor: '#28a745',
      timer: 3000,
      timerProgressBar: true
    });
  }

  private mostrarError(mensaje: string): void {
    this.alertas.modal({
      icon: 'error',
      title: 'Error',
      text: mensaje,
      confirmButtonColor: '#dc3545'
    });
  }

  private mostrarAdvertencia(mensaje: string): void {
    this.alertas.modal({
      icon: 'warning',
      title: 'Advertencia',
      text: mensaje,
      confirmButtonColor: '#ffc107'
    });
  }

  private escaparHtml(texto: string): string {
    return String(texto ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  private mostrarResumen(
    icono: 'success' | 'warning' | 'error',
    titulo: string,
    mensaje: string,
    detalles: string[] = []
  ): void {
    const maxLineas = 12;
    const lista = detalles
      .slice(0, maxLineas)
      .map(d => `<li style="margin-bottom: 4px;">${this.escaparHtml(d)}</li>`)
      .join('');
    const extra = detalles.length > maxLineas
      ? `<p style="margin-top: 8px; font-size: 0.85rem;">... y ${detalles.length - maxLineas} más</p>`
      : '';
    const bloqueLista = lista
      ? `<ul style="text-align: left; max-height: 240px; overflow: auto; font-size: 0.85rem; padding-left: 20px; margin-top: 12px;">${lista}</ul>${extra}`
      : '';

    this.alertas.modal({
      icon: icono,
      title: titulo,
      html: `<p>${this.escaparHtml(mensaje)}</p>${bloqueLista}`,
      confirmButtonColor: icono === 'error' ? '#dc3545' : icono === 'warning' ? '#ffc107' : '#28a745',
      width: '640px'
    });
  }

  private async confirmarAccion(titulo: string, mensaje: string): Promise<boolean> {
    const result = await this.alertas.modal({
      title: titulo,
      text: mensaje,
      icon: 'question',
      showCancelButton: true,
      confirmButtonColor: '#007bff',
      cancelButtonColor: '#6c757d',
      confirmButtonText: 'Sí, continuar',
      cancelButtonText: 'Cancelar'
    });
    return result.isConfirmed;
  }

  get porcentajeCopias(): number {
    const estado = this.estadoCopias;
    if (!estado || estado.total === 0) return 0;
    return Math.min(100, (estado.procesados / estado.total) * 100);
  }

  private textoCopiasGeneradas(total: number): string {
    return this.generarCopiasAlSubir && total > 0 ? ` y se generaron ${total} copias aumentadas` : '';
  }

  async iniciarGeneracionCopias(): Promise<void> {
    if (this.copiasEstado.enCurso) return;

    if (this.entrenamientoEstado.enCurso) {
      this.mostrarAdvertencia('Hay un entrenamiento en curso. Espera a que termine para generar copias');
      return;
    }

    const copias = Math.max(1, Math.min(6, Math.floor(Number(this.copiasPorVideo) || 3)));
    this.copiasPorVideo = copias;

    const categoria = this.categorias.find(c => c.id === Number(this.categoriaCopias));
    const sena = this.senaCopias.trim().toUpperCase();

    const alcance = [
      categoria ? `de la categoría "${categoria.nombre}"` : 'de todas las categorías',
      sena ? `de la seña "${sena}"` : 'de todas las señas'
    ].join(', ');

    const confirmar = await this.confirmarAccion(
      'Generar copias aumentadas',
      `Se generarán hasta ${copias} copias por cada video aprobado ${alcance}. ` +
      `${this.sobrescribirCopias ? 'Se reemplazarán las copias existentes. ' : 'Se omitirán los videos que ya tienen copias. '}` +
      `Puede tardar varios minutos y no podrás entrenar mientras corre.`
    );
    if (!confirmar) return;

    this.estadoCopias = null;

    this.copiasEstado.iniciar({
      categoria_ids: categoria ? [categoria.id] : [],
      sena,
      copias,
      sobrescribir: this.sobrescribirCopias
    }).subscribe({
      next: (response) => {
        if (!response.exito) {
          this.mostrarError(response.mensaje || 'No se pudo iniciar la generación de copias');
          return;
        }
        this.mostrarMensajeTemporal(
          `Generando copias para ${response.datos?.total_videos ?? 0} videos...`
        );
      },
      error: (err) => {
        this.mostrarError(err?.message || 'Error al iniciar la generación de copias');
      }
    });
  }

  private finalizarCopias(estado: EstadoCopias, mostrar: boolean): void {
    if (!mostrar) return;

    if (estado.error_conexion) {
      this.mostrarAdvertencia(
        'Se perdió la conexión con el servidor. La generación puede seguir en curso; recarga la página para ver el estado.'
      );
      return;
    }

    const detalles: string[] = [];
    if (estado.omitidos_con_copias > 0) {
      detalles.push(`${estado.omitidos_con_copias} videos ya tenían copias y se omitieron`);
    }
    if (estado.omitidos_keypoints_cliente > 0) {
      detalles.push(`${estado.omitidos_keypoints_cliente} videos usan keypoints del cliente y se omitieron`);
    }
    if (estado.sin_archivo.length > 0) {
      detalles.push(`Sin archivo disponible (ids): ${estado.sin_archivo.join(', ')}`);
    }
    if (estado.sin_copias_validas.length > 0) {
      detalles.push(`No se detectó la mano en ninguna copia (ids): ${estado.sin_copias_validas.join(', ')}`);
    }

    const falloGeneral = (estado.mensaje || '').startsWith('Error');
    const icono: 'success' | 'warning' | 'error' = falloGeneral
      ? 'error'
      : estado.copias_generadas > 0 && detalles.length === 0
        ? 'success'
        : 'warning';

    this.mostrarResumen(
      icono,
      icono === 'error' ? 'Error al generar copias' : 'Copias aumentadas',
      `${estado.copias_generadas} copias para ${estado.videos_con_copias} videos. ${estado.mensaje}`,
      detalles
    );
  }

  toggleModoEnsemble(): void {
    this.modoEnsemble = !this.modoEnsemble;

    if (!this.modoEnsemble) {
      const modelosActivos = this.modelos.filter(m => m.activo);
      this.modelosSeleccionadosEnsemble = modelosActivos.length > 0
        ? [modelosActivos[0].nombre]
        : [];
      this.pesosEnsemble = {};
      if (this.modelosSeleccionadosEnsemble.length > 0) {
        this.pesosEnsemble[this.modelosSeleccionadosEnsemble[0]] = 1.0;
      }
    } else {
      this.modelosSeleccionadosEnsemble = [];
      this.pesosEnsemble = {};
    }
  }

  toggleModeloEnsemble(nombreModelo: string): void {
    const index = this.modelosSeleccionadosEnsemble.indexOf(nombreModelo);

    if (index > -1) {
      this.modelosSeleccionadosEnsemble.splice(index, 1);
      delete this.pesosEnsemble[nombreModelo];
    } else {
      this.modelosSeleccionadosEnsemble.push(nombreModelo);
      this.pesosEnsemble[nombreModelo] = 1.0;
    }
  }

  estaModeloSeleccionadoEnsemble(nombreModelo: string): boolean {
    return this.modelosSeleccionadosEnsemble.includes(nombreModelo);
  }

  async aplicarEnsemble(): Promise<void> {
    if (this.modelosSeleccionadosEnsemble.length < 2) {
      this.mostrarError('Debes seleccionar al menos 2 modelos para ensemble');
      return;
    }

    if (this.configurandoEnsemble) return;

    const pesosEnOrden = this.modelosSeleccionadosEnsemble.map(
      n => this.pesosEnsemble[n] ?? 1.0
    );
    const sumaPesos = pesosEnOrden.reduce((a, b) => a + b, 0) || 1;

    const mensaje = `Activar ensemble con ${this.modelosSeleccionadosEnsemble.length} modelos:\n\n` +
      this.modelosSeleccionadosEnsemble.map((nombre, i) =>
        `${nombre}: peso ${(pesosEnOrden[i] / sumaPesos).toFixed(2)}`
      ).join('\n');

    const confirmar = await this.confirmarAccion('Configurar Ensemble', mensaje);
    if (!confirmar) return;

    this.configurandoEnsemble = true;
    this.error = null;

    this.adminService.activarMultiplesModelos(
      this.modelosSeleccionadosEnsemble,
      pesosEnOrden
    ).subscribe({
      next: (response) => {
        this.configurandoEnsemble = false;
        if (response.exito) {
          this.mostrarExito(response.mensaje || 'Ensemble configurado exitosamente');
          this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
          this.queryClient.invalidateQueries({ queryKey: QK_ENSEMBLE });
        } else {
          this.mostrarError(response.mensaje || 'Error al configurar ensemble');
        }
      },
      error: (err) => {
        this.configurandoEnsemble = false;
        this.mostrarError(err.error?.detail || err.error?.mensaje || 'Error al configurar ensemble');
      }
    });
  }

  async desactivarTodosModelos(): Promise<void> {
    const confirmar = await this.confirmarAccion(
      'Desactivar Modelos',
      '¿Desactivar todos los modelos activos?'
    );
    if (!confirmar) return;

    this.adminService.desactivarTodosModelos().subscribe({
      next: (response) => {
        if (response.exito) {
          this.mostrarExito(response.mensaje || 'Todos los modelos desactivados');
          this.modoEnsemble = false;
          this.modelosSeleccionadosEnsemble = [];
          this.pesosEnsemble = {};
          this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
          this.queryClient.invalidateQueries({ queryKey: QK_ENSEMBLE });
        } else {
          this.mostrarError(response.mensaje || 'Error al desactivar modelos');
        }
      },
      error: () => {
        this.mostrarError('Error al desactivar modelos');
      }
    });
  }

  cargarModelosParaAsignacion(): void {
    this.modelosDisponibles = [...this.modelos];
  }

  abrirModalAsignacion(): void {
    this.mostrarModalAsignacion = true;
    this.cargarModelosParaAsignacion();
  }

  cerrarModalAsignacion(): void {
    this.mostrarModalAsignacion = false;
    this.asignacionesModelo.clear();
  }

  seleccionarModeloParaCategoria(categoriaId: number, modeloId: any): void {
    const modeloIdNum = parseInt(modeloId);
    if (modeloId === 'null' || modeloId === null || modeloId === '') {
      this.asignacionesModelo.set(categoriaId, null as any);
    } else if (modeloIdNum && !isNaN(modeloIdNum)) {
      this.asignacionesModelo.set(categoriaId, modeloIdNum);
    } else {
      this.asignacionesModelo.delete(categoriaId);
    }
  }

  obtenerModeloSeleccionado(categoriaId: number): number | undefined {
    return this.asignacionesModelo.get(categoriaId);
  }

  async aplicarAsignacionesModelos(): Promise<void> {
    if (this.asignacionesModelo.size === 0) {
      this.mostrarError('No hay asignaciones para aplicar');
      return;
    }

    const confirmar = await this.confirmarAccion(
      'Aplicar Asignaciones',
      `¿Aplicar ${this.asignacionesModelo.size} asignaciones de modelos a categorías?`
    );

    if (!confirmar) return;

    this.accionEnCurso = true;
    this.error = null;

    const asignacionesArray: any[] = [];
    this.asignacionesModelo.forEach((modeloId, categoriaId) => {
      asignacionesArray.push({
        categoria_id: categoriaId,
        modelo_id: modeloId
      });
    });

    this.categoriaService.asignarModelosEnLote(asignacionesArray).subscribe({
      next: (response) => {
        this.accionEnCurso = false;
        if (response.exito) {
          this.mostrarExito(response.mensaje);
          this.cerrarModalAsignacion();
          this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS });
          this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
          this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS_CON_MODELOS });
        } else {
          this.mostrarError(response.mensaje || 'Error al aplicar asignaciones');
        }
      },
      error: (err) => {
        this.accionEnCurso = false;
        this.mostrarError('Error al aplicar asignaciones');
        console.error('Error:', err);
      }
    });
  }

  async desasignarModeloDeCategoria(categoriaId: number): Promise<void> {
    const confirmar = await this.confirmarAccion(
      'Desasignar Modelo',
      '¿Desasignar modelo de esta categoría?'
    );
    if (!confirmar) return;

    this.accionEnCurso = true;
    this.categoriaService.desasignarModelo(categoriaId).subscribe({
      next: (response) => {
        this.accionEnCurso = false;
        this.mostrarExito(response.mensaje);
        this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS_CON_MODELOS });
      },
      error: () => {
        this.accionEnCurso = false;
        this.mostrarError('Error al desasignar modelo');
      }
    });
  }

  async asignacionRapida(modelo: ModeloIA): Promise<void> {
    if (modelo.id === undefined || modelo.id === null) {
      this.mostrarError('El modelo no tiene un ID válido');
      return;
    }

    const { value: categoriaId } = await this.alertas.modal({
      title: 'Asignación Rápida',
      input: 'number',
      inputLabel: 'ID de la categoría:',
      inputPlaceholder: 'Ingresa el ID',
      showCancelButton: true,
      confirmButtonText: 'Asignar',
      cancelButtonText: 'Cancelar'
    });

    if (!categoriaId) return;

    this.accionEnCurso = true;
    this.categoriaService.asignarModelo(parseInt(categoriaId), modelo.id).subscribe({
      next: (response) => {
        this.accionEnCurso = false;
        this.mostrarExito(response.mensaje);
        this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS_CON_MODELOS });
      },
      error: () => {
        this.accionEnCurso = false;
        this.mostrarError('Error al asignar modelo');
      }
    });
  }

  prepararDatosGraficos(): void {
    if (!this.estadisticas?.por_sena) {
      return;
    }
    this.etiquetasClases = [...this.estadisticas.por_sena.map(item => item.sena)];
    this.datosClases = [...this.estadisticas.por_sena.map(item => item.videos)];
  }

  onFileSelect(event: any): void {
    const files = event.target.files;
    if (files && files.length > 0) {
      this.archivosSeleccionados = Array.from(files);
      this.error = null;
    }
  }

  onModeloFileSelect(event: any): void {
    const file = event.target.files[0];
    if (file) {
      const extension = file.name.split('.').pop()?.toLowerCase();
      if (extension === 'pth' || extension === 'pt') {
        this.archivoModeloSeleccionado = file;
        this.error = null;
        this.resultadoValidacion = null;
        this.clasesDetectadas = [];
        this.clasesModeloCarga = '';
      } else {
        this.mostrarError('Solo se permiten archivos .pth o .pt');
        this.archivoModeloSeleccionado = null;
        event.target.value = '';
      }
    }
  }

  validarModelo(): void {
    if (!this.archivoModeloSeleccionado) {
      this.mostrarError('Selecciona un archivo de modelo');
      return;
    }
    if (this.validandoModelo) return;

    this.validandoModelo = true;
    this.error = null;
    this.resultadoValidacion = null;
    this.clasesDetectadas = [];
    this.datasetService.validarModelo(this.archivoModeloSeleccionado).subscribe({
      next: (response) => {
        this.validandoModelo = false;
        if (response.exito && response.datos) {
          this.resultadoValidacion = response.datos;
          if (response.datos.valido && response.datos.clases_detectadas) {
            this.clasesDetectadas = [...response.datos.clases_detectadas];
            this.clasesModeloCarga = JSON.stringify(this.clasesDetectadas, null, 2);
            this.mostrarExito('Modelo válido y compatible - Clases detectadas automáticamente');
          } else {
            this.mostrarAdvertencia('Modelo válido y compatible - Ingresa las clases manualmente');
          }
        } else {
          this.mostrarError(response.mensaje || 'Modelo inválido');
        }
      },
      error: (err) => {
        this.validandoModelo = false;
        this.mostrarError('Error al validar el modelo');
        console.error(err);
      }
    });
  }

  formatearClases(): void {
    if (this.clasesModeloCarga.trim()) {
      try {
        const clasesArray = JSON.parse(this.clasesModeloCarga);
        this.clasesModeloCarga = JSON.stringify(clasesArray, null, 2);
        this.error = null;
      } catch (e) {
      }
    }
  }

  usarClasesDetectadas(): void {
    if (this.clasesDetectadas.length > 0) {
      this.clasesModeloCarga = JSON.stringify(this.clasesDetectadas, null, 2);
      this.mostrarExito('Clases detectadas aplicadas automáticamente');
    }
  }

  async cargarModelo(): Promise<void> {
    if (!this.archivoModeloSeleccionado) {
      this.mostrarError('Selecciona un archivo de modelo');
      return;
    }
    if (!this.nombreModeloCarga || this.nombreModeloCarga.trim().length < 3) {
      this.mostrarError('El nombre del modelo debe tener al menos 3 caracteres');
      return;
    }
    if (!this.clasesModeloCarga || this.clasesModeloCarga.trim() === '') {
      this.mostrarError('Debes especificar las clases en formato JSON');
      return;
    }
    let clasesArray: string[] = [];
    try {
      clasesArray = JSON.parse(this.clasesModeloCarga);
      if (!Array.isArray(clasesArray) || clasesArray.length < 2) {
        this.mostrarError('Las clases deben ser un array con al menos 2 elementos');
        return;
      }
      if (!clasesArray.every(item => typeof item === 'string')) {
        this.mostrarError('Todos los elementos del array deben ser strings');
        return;
      }
    } catch (e) {
      this.mostrarError('El formato de clases debe ser un JSON válido. Ejemplo: ["hola", "gracias", "adios"]');
      return;
    }

    if (this.cargandoModelo) return;

    const mensaje = `Cargar modelo "${this.nombreModeloCarga}"\n\n` +
      `Clases: ${clasesArray.length} (${clasesArray.slice(0, 3).join(', ')}${clasesArray.length > 3 ? '...' : ''})\n` +
      `Descripción: ${this.descripcionModeloCarga || 'Sin descripción'}`;

    const confirmar = await this.confirmarAccion('Cargar Modelo', mensaje);
    if (!confirmar) return;

    this.cargandoModelo = true;
    this.error = null;
    this.mensaje = null;

    this.datasetService.cargarModelo(
      this.archivoModeloSeleccionado,
      this.nombreModeloCarga.trim(),
      this.descripcionModeloCarga.trim(),
      this.clasesModeloCarga.trim()
    ).subscribe({
      next: (response) => {
        this.cargandoModelo = false;
        if (response.exito) {
          this.mostrarExito(response.mensaje || 'Modelo cargado exitosamente');
          this.limpiarFormularioCargaModelo();
          this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
        } else {
          this.mostrarError(response.mensaje || 'Error al cargar el modelo');
        }
      },
      error: (err) => {
        this.cargandoModelo = false;
        this.mostrarError(err.error?.detail || err.error?.mensaje || 'Error al cargar el modelo');
        console.error(err);
      }
    });
  }

  limpiarFormularioCargaModelo(): void {
    this.archivoModeloSeleccionado = null;
    this.nombreModeloCarga = '';
    this.descripcionModeloCarga = '';
    this.clasesModeloCarga = '';
    this.clasesDetectadas = [];
    this.resultadoValidacion = null;
    const fileInput = document.querySelector('#archivoModelo') as HTMLInputElement;
    if (fileInput) {
      fileInput.value = '';
    }
  }

  async subirVideos(): Promise<void> {
    if (this.archivosSeleccionados.length === 0) {
      this.mostrarError('Por favor selecciona al menos un video');
      return;
    }
    if (!this.categoriaSeleccionada) {
      this.mostrarError('Por favor selecciona una categoría');
      return;
    }
    if (!this.senaSeleccionada || this.senaSeleccionada.trim() === '') {
      this.mostrarError('Por favor ingresa el nombre de la seña');
      return;
    }
    if (this.accionEnCurso) return;

    this.accionEnCurso = true;
    this.error = null;
    this.mensaje = null;
    let totalSubidos = 0;
    let totalErrores = 0;
    let totalCopias = 0;
    const detallesErrores: string[] = [];
    const detallesAvisos: string[] = [];

    for (const archivo of this.archivosSeleccionados) {
      try {
        const response = await firstValueFrom(
          this.datasetService.subirVideo(
            archivo,
            this.categoriaSeleccionada!,
            this.senaSeleccionada.toUpperCase(),
            this.generarCopiasAlSubir
          )
        );
        const datos = response?.datos;

        if (!response?.exito) {
          totalErrores++;
          detallesErrores.push(`${archivo.name}: ${response?.mensaje || 'Error desconocido'}`);
        } else if (datos?.duplicado) {
          totalErrores++;
          detallesErrores.push(`${archivo.name}: descartado por el servidor como duplicado (misma seña y mismo tamaño)`);
        } else if (!datos?.id) {
          totalErrores++;
          detallesErrores.push(`${archivo.name}: el servidor respondió éxito pero no devolvió el ID del video`);
        } else {
          totalSubidos++;
          totalCopias += datos.copias_generadas ?? 0;
          if (datos.advertencia) {
            detallesAvisos.push(`${archivo.name}: ${datos.advertencia}`);
          }
        }
      } catch (error: any) {
        totalErrores++;
        detallesErrores.push(`${archivo.name}: ${error?.message || 'Error de red'}`);
      }
      this.mensaje = `Subiendo: ${totalSubidos + totalErrores}/${this.archivosSeleccionados.length}`;
    }

    const detalles = [
      ...detallesErrores,
      ...detallesAvisos.map(a => `Guardado con aviso: ${a}`)
    ];

    if (totalSubidos > 0) {
      this.limpiarFormulario();
      this.queryClient.invalidateQueries({ queryKey: QK_ESTADISTICAS });
      this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS });
      this.cargarClasesFaltantes();
    }

    this.mensaje = null;
    this.accionEnCurso = false;

    if (totalSubidos > 0 && totalErrores === 0 && detallesAvisos.length === 0) {
      this.mostrarExito(`Se subieron ${totalSubidos} video(s) correctamente${this.textoCopiasGeneradas(totalCopias)}`);
    } else if (totalSubidos > 0) {
      this.mostrarResumen(
        'warning',
        'Subida con avisos',
        `Guardados: ${totalSubidos}. Con error: ${totalErrores}. Con aviso: ${detallesAvisos.length}. Copias aumentadas: ${totalCopias}.`,
        detalles
      );
    } else {
      this.mostrarResumen('error', 'No se pudo subir ningún video', 'Revisa el detalle.', detalles);
    }
  }

  get resumenCarpeta(): ResumenCarpeta[] {
    const mapa = new Map<string, ResumenCarpeta>();
    for (const v of this.videosCarpeta) {
      const clave = `${v.categoriaId}|${v.sena}`;
      const actual = mapa.get(clave);
      if (actual) {
        actual.total++;
      } else {
        mapa.set(clave, { categoria: v.categoriaNombre, sena: v.sena, total: 1 });
      }
    }
    return Array.from(mapa.values()).sort((a, b) =>
      a.categoria.localeCompare(b.categoria) || a.sena.localeCompare(b.sena, undefined, { numeric: true })
    );
  }

  get porcentajeCarpeta(): number {
    return this.progresoCarpeta.total === 0
      ? 0
      : (this.progresoCarpeta.hechos / this.progresoCarpeta.total) * 100;
  }

  private normalizarNombre(texto: string): string {
    return (texto || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[_\-]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim()
      .toLowerCase();
  }

  private carpetasDeRuta(ruta: string): string[] {
    const partes = ruta.split('/').filter(p => p.length > 0);
    return partes.slice(0, -1);
  }

  private esVideoPermitido(nombre: string): boolean {
    const ext = nombre.split('.').pop()?.toLowerCase();
    return ext === 'mp4' || ext === 'webm';
  }

  private claveArchivo(ruta: string, archivo: File): string {
    return `${ruta}|${archivo.size}`;
  }

  private agregarAlPool(items: ArchivoPool[]): void {
    const claves = new Set(this.poolCarpeta.map(p => this.claveArchivo(p.ruta, p.archivo)));
    for (const item of items) {
      if (!this.esVideoPermitido(item.archivo.name)) continue;
      const clave = this.claveArchivo(item.ruta, item.archivo);
      if (claves.has(clave)) continue;
      claves.add(clave);
      this.poolCarpeta.push(item);
    }
    this.reconstruirCarpeta();
  }

  private reconstruirCarpeta(): void {
    this.videosCarpeta = [];
    this.omitidosCarpeta = [];
    this.erroresCarpeta = [];
    this.progresoCarpeta = { total: 0, hechos: 0, ok: 0, error: 0 };

    const categoriasPorNombre = new Map(this.categorias.map(c => [this.normalizarNombre(c.nombre), c]));
    const fija = this.categoriaSeleccionada
      ? this.categorias.find(c => c.id === Number(this.categoriaSeleccionada))
      : undefined;
    const nombreFija = fija ? this.normalizarNombre(fija.nombre) : '';

    let candidatos = this.poolCarpeta;
    if (fija) {
      const coinciden = candidatos.filter(p =>
        this.carpetasDeRuta(p.ruta).some(d => this.normalizarNombre(d) === nombreFija)
      );
      if (coinciden.length > 0) {
        const descartados = candidatos.filter(p => !coinciden.includes(p));
        this.omitidosCarpeta.push(...descartados.map(p => p.ruta));
        candidatos = coinciden;
      }
    }

    for (const item of candidatos) {
      const dirs = this.carpetasDeRuta(item.ruta);

      if (dirs.length === 0) {
        this.omitidosCarpeta.push(item.ruta);
        continue;
      }

      const carpetaSena = dirs[dirs.length - 1];
      const carpetaCategoria = dirs.length >= 2 ? dirs[dirs.length - 2] : '';
      const categoria = fija ?? categoriasPorNombre.get(this.normalizarNombre(carpetaCategoria))
        ?? categoriasPorNombre.get(this.normalizarNombre(carpetaSena));

      if (!categoria) {
        this.omitidosCarpeta.push(item.ruta);
        continue;
      }

      if (this.normalizarNombre(carpetaSena) === this.normalizarNombre(categoria.nombre)) {
        this.omitidosCarpeta.push(item.ruta);
        continue;
      }

      const sena = carpetaSena.replace(/_/g, ' ').trim().toUpperCase().slice(0, 50);
      if (!sena) {
        this.omitidosCarpeta.push(item.ruta);
        continue;
      }

      this.videosCarpeta.push({
        archivo: item.archivo,
        sena,
        categoriaId: categoria.id,
        categoriaNombre: categoria.nombre,
        ruta: item.ruta
      });
    }

    this.progresoCarpeta.total = this.videosCarpeta.length;
  }

  cambiarCategoriaCarpeta(id: number | null): void {
    this.categoriaSeleccionada = id;
    if (!this.subiendoCarpeta) {
      this.reconstruirCarpeta();
    }
  }

  onCarpetaSelect(event: any): void {
    const archivos: File[] = Array.from(event.target.files || []);
    const items: ArchivoPool[] = archivos.map(a => ({
      archivo: a,
      ruta: ((a as any).webkitRelativePath as string) || a.name
    }));
    event.target.value = '';
    this.agregarAlPool(items);
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    if (!this.subiendoCarpeta) {
      this.arrastrando = true;
    }
  }

  onDragLeave(event: DragEvent): void {
    event.preventDefault();
    this.arrastrando = false;
  }

  async onDrop(event: DragEvent): Promise<void> {
    event.preventDefault();
    this.arrastrando = false;
    if (this.subiendoCarpeta) return;

    const items = event.dataTransfer?.items;
    if (!items) return;

    const entradas: any[] = [];
    for (let i = 0; i < items.length; i++) {
      const entrada = (items[i] as any).webkitGetAsEntry?.();
      if (entrada) {
        entradas.push(entrada);
      }
    }

    const resultado: ArchivoPool[] = [];
    for (const entrada of entradas) {
      try {
        await this.recorrerEntrada(entrada, '', resultado);
      } catch (e) {
        console.error('Error leyendo carpeta arrastrada', e);
      }
    }
    this.agregarAlPool(resultado);
  }

  private async recorrerEntrada(entrada: any, prefijo: string, salida: ArchivoPool[]): Promise<void> {
    if (entrada.isFile) {
      const archivo: File = await new Promise<File>((resolver, rechazar) => entrada.file(resolver, rechazar));
      salida.push({ archivo, ruta: `${prefijo}${entrada.name}` });
      return;
    }

    if (entrada.isDirectory) {
      const lector = entrada.createReader();
      const hijos: any[] = [];
      while (true) {
        const lote: any[] = await new Promise<any[]>((resolver, rechazar) => lector.readEntries(resolver, rechazar));
        if (lote.length === 0) break;
        hijos.push(...lote);
      }
      for (const hijo of hijos) {
        await this.recorrerEntrada(hijo, `${prefijo}${entrada.name}/`, salida);
      }
    }
  }

  limpiarCarpeta(): void {
    this.poolCarpeta = [];
    this.videosCarpeta = [];
    this.omitidosCarpeta = [];
    this.erroresCarpeta = [];
    this.progresoCarpeta = { total: 0, hechos: 0, ok: 0, error: 0 };
    const input = document.querySelector('#carpetaVideos') as HTMLInputElement;
    if (input) {
      input.value = '';
    }
  }

  async subirCarpeta(): Promise<void> {
    if (this.subiendoCarpeta || this.videosCarpeta.length === 0) return;

    const confirmar = await this.confirmarAccion(
      'Subir carpeta',
      `Se subirán ${this.videosCarpeta.length} videos en ${this.resumenCarpeta.length} señas. ¿Continuar?`
    );
    if (!confirmar) return;

    this.subiendoCarpeta = true;
    this.erroresCarpeta = [];
    this.progresoCarpeta = { total: this.videosCarpeta.length, hechos: 0, ok: 0, error: 0 };

    let totalAntes: number | null = null;
    try {
      const antes = await firstValueFrom(this.datasetService.obtenerEstadisticas(true));
      totalAntes = antes?.exito && antes.datos ? antes.datos.total_videos : null;
    } catch {
      totalAntes = null;
    }

    const cola = [...this.videosCarpeta];
    const clavesFallidas = new Set<string>();
    const conAvisos: string[] = [];
    let copiasGeneradas = 0;

    const trabajador = async (): Promise<void> => {
      while (cola.length > 0) {
        const item = cola.shift();
        if (!item) return;
        const clave = this.claveArchivo(item.ruta, item.archivo);
        try {
          const respuesta = await firstValueFrom(
            this.datasetService.subirVideo(item.archivo, item.categoriaId, item.sena, this.generarCopiasAlSubir)
          );
          const datos = respuesta?.datos;

          if (!respuesta?.exito) {
            this.progresoCarpeta.error++;
            clavesFallidas.add(clave);
            this.erroresCarpeta.push(`${item.ruta}: ${respuesta?.mensaje || 'Error desconocido'}`);
          } else if (datos?.duplicado) {
            this.progresoCarpeta.error++;
            clavesFallidas.add(clave);
            this.erroresCarpeta.push(`${item.ruta}: descartado por el servidor como duplicado (misma seña y mismo tamaño)`);
          } else if (!datos?.id) {
            this.progresoCarpeta.error++;
            clavesFallidas.add(clave);
            this.erroresCarpeta.push(`${item.ruta}: el servidor respondió éxito pero no devolvió el ID del video`);
          } else {
            this.progresoCarpeta.ok++;
            copiasGeneradas += datos.copias_generadas ?? 0;
            if (datos.advertencia) {
              conAvisos.push(`${item.ruta}: ${datos.advertencia}`);
            }
          }
        } catch (e: any) {
          this.progresoCarpeta.error++;
          clavesFallidas.add(clave);
          this.erroresCarpeta.push(`${item.ruta}: ${e?.message || 'Error de red'}`);
        }
        this.progresoCarpeta.hechos++;
      }
    };

    await Promise.all(
      Array.from({ length: this.CONCURRENCIA_CARPETA }, () => trabajador())
    );

    let sinConfirmar = 0;
    if (totalAntes !== null) {
      try {
        const despues = await firstValueFrom(this.datasetService.obtenerEstadisticas(true));
        if (despues?.exito && despues.datos) {
          const crecimiento = despues.datos.total_videos - totalAntes;
          sinConfirmar = Math.max(0, this.progresoCarpeta.ok - crecimiento);
          if (sinConfirmar > 0) {
            this.erroresCarpeta.push(
              `El servidor reportó éxito en ${this.progresoCarpeta.ok} videos pero solo registró ${Math.max(0, crecimiento)} nuevos en la base de datos (faltan ${sinConfirmar}).`
            );
          }
        }
      } catch {
        sinConfirmar = 0;
      }
    }

    this.subiendoCarpeta = false;
    this.queryClient.invalidateQueries({ queryKey: QK_ESTADISTICAS });
    this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS });
    this.cargarClasesFaltantes();

    const { ok, error } = this.progresoCarpeta;

    if (ok > 0 && error === 0 && conAvisos.length === 0 && sinConfirmar === 0) {
      this.mostrarExito(`Se subieron ${ok} videos correctamente${this.textoCopiasGeneradas(copiasGeneradas)}`);
      this.limpiarCarpeta();
      this.mensaje = null;
      return;
    }

    const detalles = [
      ...this.erroresCarpeta,
      ...conAvisos.map(a => `Guardado con aviso: ${a}`)
    ];
    const progresoFinal = { ...this.progresoCarpeta };

    if (sinConfirmar === 0) {
      this.poolCarpeta = this.poolCarpeta.filter(p => clavesFallidas.has(this.claveArchivo(p.ruta, p.archivo)));
    }
    this.reconstruirCarpeta();
    this.progresoCarpeta = progresoFinal;
    this.erroresCarpeta = detalles;

    if (sinConfirmar > 0) {
      this.mostrarResumen(
        'warning',
        'Subida incompleta',
        `Se esperaban ${ok} videos nuevos pero faltan ${sinConfirmar} en el servidor.`,
        detalles
      );
    } else if (ok > 0 && error === 0) {
      this.mostrarResumen(
        'warning',
        'Subida completada con avisos',
        `Se guardaron ${ok} videos, pero ${conAvisos.length} quedaron con aviso (sin aprobar, extracción fallida o sin Drive). Copias aumentadas: ${copiasGeneradas}.`,
        detalles
      );
    } else if (ok > 0) {
      this.mostrarResumen(
        'warning',
        'Subida parcial',
        `Guardados: ${ok}. Con error: ${error}. Con aviso: ${conAvisos.length}. Copias aumentadas: ${copiasGeneradas}. Los fallidos quedaron en la lista para reintentar.`,
        detalles
      );
    } else {
      this.mostrarResumen('error', 'No se subió ningún video', 'Revisa el detalle.', detalles);
    }

    this.mensaje = null;
  }

  limpiarFormulario(): void {
    this.archivosSeleccionados = [];
    this.senaSeleccionada = '';
    const fileInput = document.querySelector('#campo-videos-subida') as HTMLInputElement;
    if (fileInput) {
      fileInput.value = '';
    }
  }

  toggleCategoriaParaEntrenamiento(categoriaId: number): void {
    const index = this.configuracion.categoria_ids.indexOf(categoriaId);
    if (index > -1) {
      this.configuracion.categoria_ids.splice(index, 1);
    } else {
      this.configuracion.categoria_ids.push(categoriaId);
    }
  }

  seleccionarTodasCategorias(): void {
    this.configuracion.categoria_ids = this.categorias.map(c => c.id);
  }

  deseleccionarTodasCategorias(): void {
    this.configuracion.categoria_ids = [];
  }

  estaCategoriaSeleccionada(categoriaId: number): boolean {
    return this.configuracion.categoria_ids.includes(categoriaId);
  }

  async iniciarEntrenamiento(): Promise<void> {
    if (this.entrenamientoEstado.enCurso) {
      this.mostrarAdvertencia('Ya hay un entrenamiento en curso');
      return;
    }

    if (this.generandoCopias) {
      this.mostrarAdvertencia('Se están generando copias aumentadas. Espera a que termine para entrenar');
      return;
    }

    if (!this.validarEntrenamiento()) {
      return;
    }

    const nombreIndicado = this.configuracion.nombre_modelo.trim();
    const porCategoria = this.configuracion.modo_entrenamiento === 'multi_modelo';

    const mensaje = `¿Estás seguro de iniciar el entrenamiento?\n\n` +
      `Configuración:\n` +
      `- Modo: ${porCategoria ? 'un modelo por categoría' : 'un solo modelo'}\n` +
      `- Nombre: ${nombreIndicado || 'automático según la categoría'}\n` +
      `- Categorías: ${this.configuracion.categoria_ids.length}\n` +
      `- Épocas: ${this.configuracion.epochs}\n\n` +
      (porCategoria
        ? `Cada modelo reemplaza al anterior de su categoría solo si no empeora; si empeora se mantiene el anterior y se te avisa.\n\n`
        : '') +
      `El entrenamiento puede tardar varios minutos. Puedes navegar a otras ` +
      `secciones mientras entrena: el progreso sigue corriendo y lo verás al volver aquí.`;

    const confirmar = await this.confirmarAccion('Iniciar Entrenamiento', mensaje);
    if (!confirmar) return;

    this.error = null;
    this.mensaje = 'Iniciando entrenamiento...';

    const configuracionEnviada = { ...this.configuracion, categoria_ids: [...this.configuracion.categoria_ids] };

    // La confirmación (SweetAlert2) puede resolver fuera de la zona de Angular: si la
    // petición se lanza desde ahí, su respuesta no dispara la detección de cambios y el
    // panel de progreso solo aparece al siguiente clic. Se lanza dentro de la zona.
    this.ngZone.run(() => this.datasetService.entrenarModeloAdaptativo(configuracionEnviada).subscribe({
      next: (response) => {
        if (response.exito && response.datos) {
          const nombres = (response.datos.modelos ?? []).map(m => m.nombre).filter(n => !!n);
          const epocasRetornadas = response.datos.epocas || configuracionEnviada.epochs;

          if (nombres.length > 0) {
            this.mostrarMensajeTemporal(`Entrenamiento iniciado: ${nombres.join(', ')}`);
            this.entrenamientoEstado.iniciarMonitoreo(nombres, epocasRetornadas, this.datasetService, response.datos.modo);
            this.resetearConfiguracionEntrenamiento();
          } else {
            this.mostrarError('No se pudo obtener el nombre del modelo');
          }
        } else {
          this.mostrarError(response.mensaje || 'Error durante el entrenamiento');
        }
      },
      error: (err) => {
        this.mostrarError(err.error?.detail || err.error?.mensaje || 'Error al iniciar entrenamiento');
      }
    }));
  }

  private validarEntrenamiento(): boolean {
    const nombre = (this.configuracion.nombre_modelo || '').trim();
    const porCategoria = this.configuracion.modo_entrenamiento === 'multi_modelo';

    if (!porCategoria && nombre === '') {
      this.mostrarError('El nombre del modelo es obligatorio');
      return false;
    }
    if (nombre !== '' && nombre.length < 3) {
      this.mostrarError('El nombre del modelo debe tener al menos 3 caracteres');
      return false;
    }
    if (nombre !== '' && !/^[A-Za-z0-9_\-]+$/.test(nombre)) {
      this.mostrarError('El nombre solo puede contener letras, números, guiones y guiones bajos');
      return false;
    }
    if (!this.estadisticas || this.estadisticas.videos_aprobados < 5) {
      this.mostrarError('Necesitas al menos 5 videos aprobados');
      return false;
    }
    if (this.configuracion.categoria_ids.length === 0) {
      this.mostrarError('Debes seleccionar al menos una categoría');
      return false;
    }
    if (!this.configuracion.epochs || this.configuracion.epochs < 10) {
      this.mostrarError('Las épocas deben ser mayores a 10');
      return false;
    }
    if (this.configuracion.epochs > 500) {
      this.mostrarError('Las épocas no pueden ser mayores a 500');
      return false;
    }
    return true;
  }

  async alternarEstado(modelo: ModeloIA): Promise<void> {
    if (!modelo.nombre) return;

    if (this.modoEnsemble && this.modelosSeleccionadosEnsemble.length > 1) {
      this.mostrarError('En modo ensemble usa la configuración de ensemble para activar/desactivar modelos');
      return;
    }

    const accion = modelo.activo ? 'desactivar' : 'activar';
    const confirmar = await this.confirmarAccion(
      `${accion.charAt(0).toUpperCase() + accion.slice(1)} Modelo`,
      `¿Estás seguro de ${accion} el modelo "${modelo.nombre}"?`
    );
    if (!confirmar) return;

    const servicio = modelo.activo
      ? this.adminService.toggleModelo(modelo.nombre)
      : this.adminService.activarModelo(modelo.nombre);

    servicio.subscribe({
      next: (res) => {
        this.mostrarExito(res.mensaje || `Modelo ${modelo.activo ? 'desactivado' : 'activado'}`);
        this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
        this.queryClient.invalidateQueries({ queryKey: QK_ENSEMBLE });
      },
      error: () => {
        this.mostrarError(`Error al ${modelo.activo ? 'desactivar' : 'activar'} modelo`);
      }
    });
  }

  async eliminarModelo(modelo: ModeloIA, eliminarVideos = false): Promise<void> {
    const mensaje = eliminarVideos
      ? `¿Eliminar "${modelo.nombre}" Y TODOS sus videos asociados?`
      : `¿Eliminar el modelo "${modelo.nombre}"?`;

    const confirmar = await this.confirmarAccion('Eliminar Modelo', mensaje);
    if (!confirmar) return;

    this.adminService.eliminarModelo(modelo.nombre, eliminarVideos).subscribe({
      next: (res) => {
        this.mostrarExito(res.mensaje || 'Modelo eliminado');
        this.queryClient.invalidateQueries({ queryKey: QK_MODELOS });
        this.queryClient.invalidateQueries({ queryKey: QK_ENSEMBLE });
        if (eliminarVideos) {
          this.queryClient.invalidateQueries({ queryKey: QK_ESTADISTICAS });
          this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS });
        }
      },
      error: (err) => {
        this.mostrarError(err.error?.mensaje || 'Error al eliminar modelo');
      }
    });
  }

  private guardarBlob(blob: Blob, nombreArchivo: string): void {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = nombreArchivo;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  async descargarModelo(modelo: ModeloIA): Promise<void> {
    if (!modelo.nombre || this.descargandoModelo) return;
    this.descargandoModelo = modelo.nombre;
    try {
      const blob = await firstValueFrom(this.adminService.descargarModelo(modelo.nombre));
      this.guardarBlob(blob, `${modelo.nombre}.pth`);
      this.mostrarExito(`Modelo ${modelo.nombre} descargado`);
    } catch {
      this.mostrarError('Error al descargar el modelo');
    } finally {
      this.descargandoModelo = null;
    }
  }

  async descargarMetadatosModelo(modelo: ModeloIA): Promise<void> {
    if (!modelo.nombre) return;
    try {
      const blob = await firstValueFrom(this.adminService.descargarMetadatosModelo(modelo.nombre));
      this.guardarBlob(blob, `${modelo.nombre}.meta.json`);
      this.mostrarExito('Metadatos descargados');
    } catch {
      this.mostrarError('No se encontraron metadatos para este modelo');
    }
  }

  async verConfusionesModelo(modelo: ModeloIA): Promise<void> {
    if (!modelo.nombre) return;
    try {
      const res = await firstValueFrom(this.adminService.verMetadatosModelo(modelo.nombre));
      if (!res.exito) {
        this.mostrarError('No se pudieron cargar los metadatos');
        return;
      }
      const texto = JSON.stringify(res.datos, null, 2);

      await this.alertas.modal({
        title: `Metadatos de ${this.escaparHtml(modelo.nombre)}`,
        html: `
          <div style="text-align:left">
            <p style="margin-bottom:8px">
              <a href="#" id="btn-descargar-meta" style="text-decoration:underline;color:#0072b2">
                Descargar .meta.json
              </a>
            </p>
            <pre style="max-height:60vh;overflow:auto;background:#0f172a;color:#e2e8f0;padding:12px;border-radius:6px;font-size:0.72rem;text-align:left">${this.escaparHtml(texto)}</pre>
          </div>`,
        width: '900px',
        showCloseButton: true,
        showConfirmButton: false,
        didOpen: () => {
          document.getElementById('btn-descargar-meta')?.addEventListener('click', async (ev) => {
            ev.preventDefault();
            await this.descargarMetadatosModelo(modelo);
          });
        }
      });
    } catch {
      this.mostrarError('Error al consultar el modelo');
    }
  }

  async verCatalogosConfusiones(): Promise<void> {
    try {
      const res = await firstValueFrom(this.adminService.listarCatalogosConfusiones());
      const catalogos: any[] = res?.datos?.catalogos ?? [];
      if (catalogos.length === 0) {
        this.mostrarAdvertencia('No hay catálogos de confusiones generados aún');
        return;
      }
      const html = catalogos.map(c =>
        `<button type="button" class="btn-cat" data-nombre="${this.escaparHtml(c.nombre)}"
          style="display:block;width:100%;margin:6px 0;padding:10px;border:1px solid #0072b2;background:#fff;color:#0072b2;border-radius:6px;cursor:pointer;text-align:left">
          <strong>${this.escaparHtml(c.nombre)}</strong>
          <span style="float:right;color:#6c757d">${(c.bytes / 1024).toFixed(1)} KB</span>
        </button>`
      ).join('');

      await this.alertas.modal({
        title: 'Catálogos de confusiones',
        html: `<div style="text-align:left;max-height:60vh;overflow:auto">${html}</div>`,
        width: '640px',
        showConfirmButton: false,
        showCloseButton: true,
        didOpen: () => {
          document.querySelectorAll('.btn-cat').forEach(el => {
            el.addEventListener('click', async (ev) => {
              const nombre = (ev.currentTarget as HTMLElement).getAttribute('data-nombre');
              if (nombre) await this.verCatalogoConfusiones(nombre);
            });
          });
        }
      });
    } catch {
      this.mostrarError('Error al listar catálogos');
    }
  }

  async verCatalogoConfusiones(nombre: string): Promise<void> {
    try {
      const res = await firstValueFrom(this.adminService.verCatalogoConfusiones(nombre));
      if (!res.exito) return;
      const texto = JSON.stringify(res.datos, null, 2);
      await this.alertas.modal({
        title: `Catálogo: ${nombre}`,
        html: `<pre style="max-height:60vh;overflow:auto;background:#0f172a;color:#e2e8f0;padding:12px;border-radius:6px;font-size:0.72rem;text-align:left">${this.escaparHtml(texto)}</pre>`,
        width: '900px',
        showConfirmButton: false,
        showCloseButton: true
      });
    } catch {
      this.mostrarError('Error al cargar el catálogo');
    }
  }

  private obtenerCalidadModelo(accuracy?: number): string {
    if (!accuracy) return 'Sin datos';
    if (accuracy >= 0.95) return 'Excelente';
    if (accuracy >= 0.90) return 'Muy Bueno';
    if (accuracy >= 0.80) return 'Bueno';
    if (accuracy >= 0.70) return 'Regular';
    return 'Necesita Mejora';
  }

  etiquetaOrigen(origen?: string | null): string {
    const valor = (origen || '').toLowerCase();
    if (valor.includes('local')) return 'Local';
    if (valor.includes('cargado')) return 'Cargado';
    if (valor.includes('transfer')) return 'Transfer';
    return origen || 'N/A';
  }

  claseOrigen(origen?: string | null): string {
    const valor = (origen || '').toLowerCase();
    if (valor.includes('local')) return 'bg-info';
    if (valor.includes('cargado')) return 'bg-warning text-dark';
    return 'bg-secondary';
  }

  obtenerColorEstado(): string {
    if (!this.estadisticas) return 'secondary';
    const total = this.estadisticas.videos_aprobados;
    if (total >= 20) return 'success';
    if (total >= 10) return 'warning';
    return 'danger';
  }

  obtenerMensajeEstado(): string {
    if (!this.estadisticas) return 'Sin datos';
    const total = this.estadisticas.videos_aprobados;
    if (total >= 20) return 'Dataset listo';
    if (total >= 10) return 'Dataset mínimo';
    return 'Insuficiente';
  }

  get ensembleActivo(): ModeloEnsembleVista[] {
    const activos = this.modelos.filter(m => m.activo);
    if (activos.length === 0) return [];

    const configurados = ((this.configuracionEnsemble as any)?.modelos ?? []) as any[];

    return activos.map((modelo, i) => {
      const config = configurados.find(c =>
        (c?.nombre ?? c?.nombre_modelo ?? c?.name) === modelo.nombre
      ) ?? configurados[i];

      const pesoConfigurado = Number(config?.peso ?? config?.weight ?? config?.peso_normalizado);
      const peso = config && Number.isFinite(pesoConfigurado) ? pesoConfigurado : 1 / activos.length;

      return {
        nombre: modelo.nombre,
        peso,
        accuracy: Number(modelo.accuracy) || 0
      };
    });
  }

  get totalVideosAprobados(): number {
    return this.estadisticas?.videos_aprobados || 0;
  }

  get accuracyPorcentaje(): string {
    return `${(this.accuracyActual * 100).toFixed(2)}%`;
  }

  get trainAccuracyPorcentaje(): string {
    return `${(this.trainAccuracyActual * 100).toFixed(2)}%`;
  }

  get lossFormateado(): string {
    return this.lossActual.toFixed(4);
  }

  get trainLossFormateado(): string {
    return this.trainLossActual.toFixed(4);
  }

  get clasesTexto(): string {
    if (!this.clasesActuales || this.clasesActuales.length === 0) {
      return 'Cargando...';
    }
    const maxMostrar = 5;
    if (this.clasesActuales.length <= maxMostrar) {
      return this.clasesActuales.join(', ');
    }
    const primeras = this.clasesActuales.slice(0, maxMostrar).join(', ');
    const restantes = this.clasesActuales.length - maxMostrar;
    return `${primeras} ... (+${restantes} más)`;
  }

  get tieneClasesDetectadas(): boolean {
    return this.clasesDetectadas.length > 0;
  }

  get textoClasesDetectadas(): string {
    if (!this.tieneClasesDetectadas) return '';
    return this.clasesDetectadas.slice(0, 5).join(', ') +
      (this.clasesDetectadas.length > 5 ? ` ... (+${this.clasesDetectadas.length - 5} más)` : '');
  }

  get modelosDisponiblesEnsemble(): ModeloIA[] {
    return this.modelos.filter(m => !m.activo);
  }

  get tieneModelosSuficientesParaEnsemble(): boolean {
    return this.modelos.length >= 2;
  }

  get textoEstadoEnsemble(): string {
    if (!this.modoEnsemble) {
      return 'Modo individual';
    }
    if (this.modelosSeleccionadosEnsemble.length < 2) {
      return 'Selecciona al menos 2 modelos';
    }
    return `Ensemble con ${this.modelosSeleccionadosEnsemble.length} modelos`;
  }

  limpiarSeleccionEnsemble(): void {
    this.modelosSeleccionadosEnsemble = [];
    this.pesosEnsemble = {};
    this.mostrarExito('Selección de ensemble limpiada');
  }

  actualizarPesoEnsemble(nombreModelo: string, event: any): void {
    const nuevoPeso = parseFloat(event.target.value);
    if (nuevoPeso && nuevoPeso > 0) {
      this.pesosEnsemble[nombreModelo] = nuevoPeso;
    } else {
      this.pesosEnsemble[nombreModelo] = 1.0;
      event.target.value = '1.0';
    }
  }
}