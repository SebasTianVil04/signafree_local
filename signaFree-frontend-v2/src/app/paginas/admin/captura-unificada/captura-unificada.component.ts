import { Component, OnInit, OnDestroy, ViewChild, ElementRef, NgZone, ChangeDetectorRef, inject } from '@angular/core';
import { DomSanitizer, SafeUrl } from '@angular/platform-browser';
import { Subject, Subscription } from 'rxjs';
import { finalize, takeUntil } from 'rxjs/operators';
import { CapturaService } from '../../../servicios/captura.service';
import { CategoriaService, Categoria } from '../../../servicios/categoria.service';
import { SenaCategoriaService, SenaCategoria } from '../../../servicios/sena-categoria.service';
import { HandDetectionService } from '../../../servicios/hand-detection.service';
import { PrivacyFilterService } from '../../../servicios/privacy-filter.service';
import { ArchivosService } from '../../../servicios/archivos.service';
import { Results } from '@mediapipe/hands';
import { AlertasService } from '../../../servicios/alertas.service';

interface ItemSubida {
  blob: Blob;
  categoriaId: number;
  senaId: number;
  senaNombre: string;
  nombreArchivo: string;
  porcentajeMano: number;
}

interface ItemEspejo {
  blob: Blob;
  mimeType: string;
  sena: SenaCategoria;
  porcentajeMano: number;
  sufijo: string;
  datasetId: number | null;
}

interface ConfigCaptura {
  metaVideos?: number;
  categoriaId?: number;
  modoAutomatico?: boolean;
  filtroPrivacidadActivo?: boolean;
  modoLote?: boolean;
  clipsPorLote?: number;
}

type FaseCaptura = 'inactiva' | 'posicionando' | 'cuenta' | 'grabando';

const CLAVE_CONFIG = 'configCapturaUnificada';

@Component({
  selector: 'app-captura-unificada',
  templateUrl: './captura-unificada.component.html',
  styleUrls: ['./captura-unificada.component.scss'],
  standalone: false
})
export class CapturaUnificadaComponent implements OnInit, OnDestroy {
  private readonly alertas = inject(AlertasService);
  @ViewChild('videoElement', { static: false }) videoElement!: ElementRef<HTMLVideoElement>;
  @ViewChild('canvasElement', { static: false }) canvasElement!: ElementRef<HTMLCanvasElement>;
  @ViewChild('inputImagenReferencia', { static: false }) inputImagenReferencia!: ElementRef<HTMLInputElement>;

  categorias: Categoria[] = [];
  categoriaSeleccionada: Categoria | null = null;

  senasDisponibles: SenaCategoria[] = [];
  senaActual: SenaCategoria | null = null;
  indiceSenaActual: number = 0;
  cargandoSenas: boolean = false;

  camaraActiva: boolean = false;
  deteccionActiva: boolean = false;
  grabando: boolean = false;
  error: string | null = null;

  // Los mensajes informativos se ocultan solos a los pocos segundos, salvo mientras
  // hay una grabación o lote en curso (esos estados deben seguir visibles).
  private _mensaje: string | null = null;
  private timerOcultarMensaje: ReturnType<typeof setTimeout> | null = null;
  private readonly MS_OCULTAR_MENSAJE = 4000;

  get mensaje(): string | null {
    return this._mensaje;
  }

  set mensaje(valor: string | null) {
    this._mensaje = valor;
    if (this.timerOcultarMensaje) {
      clearTimeout(this.timerOcultarMensaje);
      this.timerOcultarMensaje = null;
    }
    if (valor && !this.grabando && !this.loteActivo) {
      this.timerOcultarMensaje = setTimeout(() => {
        this.timerOcultarMensaje = null;
        this._mensaje = null;
        this.refrescarVista(true);
      }, this.MS_OCULTAR_MENSAJE);
    }
  }

  cargandoCategorias: boolean = true;

  manoDetectada: boolean = false;
  numeroManos: number = 0;

  fase: FaseCaptura = 'inactiva';
  cuenta: number = 3;
  posicionOk: boolean = false;

  videosCapturados: number = 0;
  metaVideos: number = 20;
  readonly metasDisponibles: number[] = [10, 20, 30, 50, 100, 150, 200];

  pendientesSubida: number = 0;
  private colaSubida: ItemSubida[] = [];
  private enSubida: ItemSubida[] = [];
  private colaEspejos: ItemEspejo[] = [];
  private espejoEnCurso: ItemEspejo | null = null;
  private enProceso: boolean = false;
  private readonly MAX_PENDIENTES = 4;
  private readonly MAX_SUBIDAS_SIMULTANEAS = 1;

  tiempoGrabacion: number = 0;
  maxTiempoGrabacion: number = 3;
  tiempoInicio: number = 0;
  private intervaloGrabacion: ReturnType<typeof setInterval> | null = null;
  private timeoutFinGrabacion: ReturnType<typeof setTimeout> | null = null;
  private timeoutSeguridadStop: ReturnType<typeof setTimeout> | null = null;
  private finalizarActual: (() => void) | null = null;

  mediaRecorder: any = null;
  recordedChunks: Blob[] = [];
  streamCaptura: any = null;
  streamOriginal: MediaStream | null = null;

  private canvasEspejo: HTMLCanvasElement | null = null;
  private videoFuenteEspejo: HTMLVideoElement | null = null;
  private streamFuenteEspejo: MediaStream | null = null;
  private rafEspejo: number | null = null;

  private tomaPreparada = false;
  private tomaPreparadaEn = 0;
  private usaFiltroPreparado = false;
  private timerArranque: ReturnType<typeof setTimeout> | null = null;
  private timerRespaldoInicio: ReturnType<typeof setTimeout> | null = null;
  private readonly MS_CALENTAMIENTO_MIN = 250;
  private readonly MS_RESPALDO_INICIO = 700;
  private readonly PREFERIR_MP4 = false;
  private readonly MS_ENVIO_TOMA_CON_FILTRO = 66;
  private readonly MS_ENVIO_TOMA_SIN_FILTRO = 150;

  videoPreviewUrl: SafeUrl | null = null;
  private videoPreviewObjectUrl: string | null = null;
  mostrarReferencia: boolean = true;
  imagenCargada: boolean = false;
  imagenError: boolean = false;
  subiendoImagen: boolean = false;

  urlReferencia: string = '';
  cargandoReferencia: boolean = false;

  nuevaSenaTexto: string = '';
  mostrarInputSena: boolean = false;
  editandoSenaId: number | null = null;

  modoAutomatico: boolean = true;
  filtroPrivacidadActivo: boolean = true;
  private framesTotalesGrabacion: number = 0;
  private framesConManoGrabacion: number = 0;
  private porcentajeManoUltimaToma: number = 0;
  progresoEstabilidad: number = 0;

  private readonly SEGUNDOS_CUENTA = 3;
  private readonly MS_POSICION_ESTABLE = 1000;
  private readonly MAX_FRAMES_SIN_POSICION = 10;
  private readonly MS_REFRESCO_VISTA = 100;
  private posicionOkDesde: number = 0;
  private framesSinPosicion: number = 0;
  private cuentaAutomatica: boolean = false;
  private timerCuenta: ReturnType<typeof setInterval> | null = null;

  cooldownActivo: boolean = false;
  private readonly COOLDOWN_MS = 1000;
  private temporizadorCooldown: ReturnType<typeof setTimeout> | null = null;

  private modoAutomaticoPrevioACapturaMasiva: boolean | null = null;

  modoLote: boolean = false;
  clipsPorLote: number = 10;
  readonly clipsPorLoteDisponibles: number[] = [5, 10, 15, 20];

  loteActivo: boolean = false;
  clipsObjetivoLote: number = 0;
  clipsCompletadosLote: number = 0;
  clipsEncoladosLote: number = 0;
  clipsDescartadosLote: number = 0;
  progresoClipLote: number = 0;

  private loteTerminando: boolean = false;
  private cuentaEsLote: boolean = false;
  private loteId: string = '';
  private loteSena: SenaCategoria | null = null;
  private recorderClip: any = null;
  private recordersCerrandose: number = 0;
  private inicioLoteMs: number = 0;
  private timerClipLote: ReturnType<typeof setTimeout> | null = null;
  private audioCtx: AudioContext | null = null;
  private readonly MIN_PORCENTAJE_MANO_CLIP = 20;
  private readonly MS_SEGURIDAD_CIERRE_LOTE = 3000;

  private iniciandoCamara = false;
  private ultimoRefrescoVista = 0;
  private destruido = false;
  private readonly destroy$ = new Subject<void>();
  private senasSub?: Subscription;
  private conteoSub?: Subscription;
  private referenciaSub?: Subscription;
  private configGuardada: ConfigCaptura | null = null;

  constructor(
    private capturaService: CapturaService,
    private categoriaService: CategoriaService,
    private senaCategoriaService: SenaCategoriaService,
    private handDetectionService: HandDetectionService,
    private privacyFilter: PrivacyFilterService,
    private archivosService: ArchivosService,
    private sanitizer: DomSanitizer,
    private ngZone: NgZone,
    private cdr: ChangeDetectorRef
  ) { }

  ngOnInit(): void {
    this.cargarConfiguracion();
    this.cargarCategorias();
    this.handDetectionService.precargar().catch(() => { });
  }

  ngOnDestroy(): void {
    this.destruido = true;
    this.destroy$.next();
    this.destroy$.complete();

    if (this.temporizadorCooldown) {
      clearTimeout(this.temporizadorCooldown);
      this.temporizadorCooldown = null;
    }

    if (this.timerOcultarMensaje) {
      clearTimeout(this.timerOcultarMensaje);
      this.timerOcultarMensaje = null;
    }

    this.detenerCamara();
    this.limpiarRecursos();
  }

  get categoriaDatasetId(): number | null {
    const c = this.categoriaSeleccionada;
    return c ? (c.dataset_id ?? c.id) : null;
  }

  get clipEnCursoLote(): number {
    return Math.min(this.clipsCompletadosLote + 1, Math.max(1, this.clipsObjetivoLote));
  }

  get duracionLoteSegundos(): number {
    return this.clipsPorLote * this.maxTiempoGrabacion;
  }

  private get loteBloqueaSubida(): boolean {
    return this.loteActivo || this.loteTerminando;
  }

  trackByCategoria(_: number, categoria: Categoria): number {
    return categoria.id;
  }

  trackBySena(_: number, sena: SenaCategoria): number {
    return sena.id;
  }


  cerrarAlerta(tipo: 'error' | 'mensaje'): void {
    if (tipo === 'error') {
      this.error = null;
    } else {
      this.mensaje = null;
    }
  }

  private refrescarVista(forzar: boolean = false): void {
    if (this.destruido) return;

    const ahora = performance.now();
    if (!forzar && ahora - this.ultimoRefrescoVista < this.MS_REFRESCO_VISTA) return;

    this.ultimoRefrescoVista = ahora;
    this.cdr.detectChanges();
  }

  private leerConfiguracion(): ConfigCaptura | null {
    try {
      const raw = localStorage.getItem(CLAVE_CONFIG);
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      console.warn('Error cargando configuración:', e);
      return null;
    }
  }

  private cargarConfiguracion(): void {
    const config = this.leerConfiguracion();
    this.configGuardada = config;
    if (!config) return;

    if (config.metaVideos && this.metasDisponibles.includes(config.metaVideos)) {
      this.metaVideos = config.metaVideos;
    }
    if (typeof config.modoAutomatico === 'boolean') {
      this.modoAutomatico = config.modoAutomatico;
    }
    if (typeof config.filtroPrivacidadActivo === 'boolean') {
      this.filtroPrivacidadActivo = config.filtroPrivacidadActivo;
    }
    if (typeof config.modoLote === 'boolean') {
      this.modoLote = config.modoLote;
    }
    if (config.clipsPorLote && this.clipsPorLoteDisponibles.includes(config.clipsPorLote)) {
      this.clipsPorLote = config.clipsPorLote;
    }
  }

  private guardarConfiguracion(): void {
    const config: ConfigCaptura = {
      metaVideos: this.metaVideos,
      categoriaId: this.categoriaSeleccionada?.id,
      modoAutomatico: this.modoAutomatico,
      filtroPrivacidadActivo: this.filtroPrivacidadActivo,
      modoLote: this.modoLote,
      clipsPorLote: this.clipsPorLote
    };
    try {
      localStorage.setItem(CLAVE_CONFIG, JSON.stringify(config));
    } catch (e) {
      console.warn('No se pudo guardar la configuración:', e);
    }
  }

  cargarCategorias(): void {
    this.cargandoCategorias = true;

    this.categoriaService.listarCategorias(true).pipe(
      takeUntil(this.destroy$)
    ).subscribe({
      next: (response) => {
        if (response.exito && response.datos) {
          this.categorias = response.datos.filter(c => c.activa);

          const guardada = this.categorias.find(c => c.id === this.configGuardada?.categoriaId);
          const inicial = guardada ?? this.categorias[0];
          if (inicial) {
            this.seleccionarCategoria(inicial);
          }
        } else {
          this.error = response.mensaje || 'No se pudieron cargar las categorías';
        }
        this.cargandoCategorias = false;
        this.refrescarVista(true);
      },
      error: (err) => {
        console.error('Error cargando categorías:', err);
        this.error = 'No se pudieron cargar las categorías';
        this.cargandoCategorias = false;
        this.refrescarVista(true);
      }
    });
  }

  seleccionarCategoria(categoria: Categoria): void {
    this.categoriaSeleccionada = categoria;
    this.videosCapturados = 0;
    this.mostrarInputSena = false;
    this.nuevaSenaTexto = '';
    this.cargarSenasDeCategoria(categoria.id);
    this.guardarConfiguracion();
    this.mensaje = `Categoría seleccionada: ${categoria.nombre}`;
    this.error = null;
  }

  private cargarSenasDeCategoria(categoriaId: number): void {
    this.senasSub?.unsubscribe();
    this.cargandoSenas = true;

    this.senasSub = this.senaCategoriaService.listarSenas(categoriaId).pipe(
      takeUntil(this.destroy$)
    ).subscribe({
      next: (respuesta) => {
        if (respuesta.exito) {
          this.senasDisponibles = [...respuesta.datos].sort((a, b) => a.orden - b.orden);
          if (this.senasDisponibles.length > 0) {
            this.indiceSenaActual = 0;
            this.senaActual = this.senasDisponibles[0];
            this.actualizarUrlReferencia();
            this.sincronizarConteo();
          } else {
            this.senaActual = null;
            this.indiceSenaActual = 0;
            this.mostrarInputSena = true;
            this.actualizarUrlReferencia();
          }
        }
        this.cargandoSenas = false;
        this.refrescarVista(true);
      },
      error: (err) => {
        console.error('Error cargando señas:', err);
        this.error = 'No se pudieron cargar las señas de esta categoría';
        this.cargandoSenas = false;
        this.refrescarVista(true);
      }
    });
  }

  cambiarMetaVideos(nuevaMeta: number): void {
    this.metaVideos = nuevaMeta;
    this.guardarConfiguracion();
    this.mensaje = `Meta actualizada: ${nuevaMeta} videos por seña (cada toma guarda 2 versiones)`;
  }

  toggleModoAutomatico(): void {
    this.modoAutomatico = !this.modoAutomatico;
    this.posicionOkDesde = 0;
    this.progresoEstabilidad = 0;
    this.guardarConfiguracion();
    this.mensaje = this.modoAutomatico
      ? 'Auto-grabación activada: al ubicarte bien se iniciará la cuenta regresiva'
      : 'Auto-grabación desactivada: usa el botón "Grabar Video"';
  }

  toggleFiltroPrivacidad(): void {
    if (this.grabando || this.fase === 'cuenta') return;
    this.filtroPrivacidadActivo = !this.filtroPrivacidadActivo;
    this.guardarConfiguracion();
    this.mensaje = this.filtroPrivacidadActivo
      ? 'Filtro de privacidad activado: el rostro no se grabará'
      : 'Filtro de privacidad desactivado: se grabará la imagen completa';
  }

  toggleModoLote(): void {
    if (this.grabando || this.fase === 'cuenta' || this.loteTerminando) return;
    this.modoLote = !this.modoLote;
    this.posicionOkDesde = 0;
    this.progresoEstabilidad = 0;
    this.guardarConfiguracion();
    this.mensaje = this.modoLote
      ? `Captura por lotes activada: se graban ${this.duracionLoteSegundos} s seguidos y se dividen en ${this.clipsPorLote} clips de ${this.maxTiempoGrabacion} s (cada clip guarda 2 videos: espejo + original). Haz la seña una vez por clip (suena un pitido en cada cambio)`
      : 'Captura por lotes desactivada: se graba un video por toma';
  }

  cambiarClipsPorLote(cantidad: number): void {
    if (this.grabando || this.fase === 'cuenta' || this.loteTerminando) return;
    this.clipsPorLote = cantidad;
    this.guardarConfiguracion();
    this.mensaje = `Lote de ${cantidad} clips (${this.duracionLoteSegundos} s seguidos, ${cantidad * 2} videos en total)`;
  }

  private actualizarUrlReferencia(): void {
    this.referenciaSub?.unsubscribe();
    this.urlReferencia = '';
    this.imagenCargada = false;
    this.imagenError = false;

    const sena = this.senaActual;
    if (!sena?.archivo_referencia) {
      this.cargandoReferencia = false;
      return;
    }

    this.cargandoReferencia = true;
    this.referenciaSub = this.archivosService.urlReferencia(sena.archivo_referencia).pipe(
      takeUntil(this.destroy$)
    ).subscribe({
      next: (url) => {
        if (this.senaActual?.id !== sena.id) return;
        this.urlReferencia = url;
        this.cargandoReferencia = false;
        this.refrescarVista(true);
      },
      error: () => {
        if (this.senaActual?.id !== sena.id) return;
        this.imagenError = true;
        this.cargandoReferencia = false;
        this.refrescarVista(true);
      }
    });
  }

  tieneReferencia(): boolean {
    return !!this.senaActual?.archivo_referencia;
  }

  esVideoReferencia(): boolean {
    return this.senaActual?.tipo_referencia === 'video';
  }

  esImagenReferencia(): boolean {
    return this.senaActual?.tipo_referencia === 'imagen';
  }

  toggleReferencia(): void {
    this.mostrarReferencia = !this.mostrarReferencia;
  }

  onImageError(event: any): void {
    this.imagenCargada = false;
    this.imagenError = true;
    event.target.style.display = 'none';
  }

  onImageLoad(event: any): void {
    this.imagenCargada = true;
    this.imagenError = false;
    event.target.style.display = 'block';
  }

  abrirSelectorImagen(): void {
    this.inputImagenReferencia?.nativeElement.click();
  }

  onArchivoReferenciaSeleccionado(event: Event): void {
    if (!this.categoriaSeleccionada || !this.senaActual) return;

    const input = event.target as HTMLInputElement;
    const archivo = input.files?.[0];
    if (!archivo) return;

    this.subiendoImagen = true;
    this.senaCategoriaService.subirArchivoReferencia(this.categoriaSeleccionada.id, this.senaActual.id, archivo).pipe(
      takeUntil(this.destroy$)
    ).subscribe({
      next: (respuesta) => {
        if (respuesta.exito) {
          this.senaActual = respuesta.datos;
          const indice = this.senasDisponibles.findIndex(s => s.id === respuesta.datos.id);
          if (indice >= 0) this.senasDisponibles[indice] = respuesta.datos;
          this.archivosService.limpiarCache();
          this.actualizarUrlReferencia();
          this.mensaje = respuesta.datos.tipo_referencia === 'video'
            ? 'Video de referencia actualizado'
            : 'Imagen de referencia actualizada';
        }
        this.subiendoImagen = false;
        input.value = '';
      },
      error: (err) => {
        this.error = err.error?.detail || 'Error al subir el archivo de referencia';
        this.subiendoImagen = false;
        input.value = '';
      }
    });
  }

  async eliminarReferencia(): Promise<void> {
    if (!this.categoriaSeleccionada || !this.senaActual) return;

    if (!await this.alertas.confirmar({ titulo: '¿Eliminar la referencia de esta seña?', peligro: true })) return;

    this.senaCategoriaService.eliminarArchivoReferencia(this.categoriaSeleccionada.id, this.senaActual.id).pipe(
      takeUntil(this.destroy$)
    ).subscribe({
      next: (respuesta) => {
          this.refrescarVista(true);
        if (respuesta.exito) {
          this.senaActual = respuesta.datos;
          const indice = this.senasDisponibles.findIndex(s => s.id === respuesta.datos.id);
          if (indice >= 0) this.senasDisponibles[indice] = respuesta.datos;
          this.archivosService.limpiarCache();
          this.actualizarUrlReferencia();
          this.alertas.exito('Referencia eliminada');
        }
      },
      error: (err) => {
          this.refrescarVista(true);
        this.error = err.error?.detail || 'Error al eliminar la referencia';
      }
    });
  }

  agregarSena(): void {
    if (!this.categoriaSeleccionada) return;

    if (this.nuevaSenaTexto.trim() === '') {
      this.error = 'Por favor ingresa el nombre de la seña';
      return;
    }

    const nombre = this.nuevaSenaTexto.trim().toUpperCase();

    if (this.editandoSenaId !== null) {
      this.senaCategoriaService.actualizarSena(this.categoriaSeleccionada.id, this.editandoSenaId, { nombre }).pipe(
        takeUntil(this.destroy$)
      ).subscribe({
        next: (respuesta) => {
            this.refrescarVista(true);
          if (respuesta.exito) {
            const indice = this.senasDisponibles.findIndex(s => s.id === this.editandoSenaId);
            if (indice >= 0) this.senasDisponibles[indice] = respuesta.datos;
            this.senaActual = respuesta.datos;
            this.actualizarUrlReferencia();
            this.alertas.exito(`Seña actualizada: ${nombre}`);
          }
          this.finalizarEdicionSena();
        },
        error: (err) => {
            this.refrescarVista(true);
          this.error = err.error?.detail || 'Error al actualizar la seña';
        }
      });
      return;
    }

    const maxOrden = this.senasDisponibles.length > 0
      ? Math.max(...this.senasDisponibles.map(s => s.orden))
      : 0;

    this.senaCategoriaService.crearSena(this.categoriaSeleccionada.id, { nombre, orden: maxOrden + 1 }).pipe(
      takeUntil(this.destroy$)
    ).subscribe({
      next: (respuesta) => {
          this.refrescarVista(true);
        if (respuesta.exito) {
          this.senasDisponibles.push(respuesta.datos);
          this.senaActual = respuesta.datos;
          this.indiceSenaActual = this.senasDisponibles.length - 1;
          this.videosCapturados = 0;
          this.actualizarUrlReferencia();
          this.alertas.exito(`Seña agregada: ${nombre}`);
        }
        this.finalizarEdicionSena();
      },
      error: (err) => {
          this.refrescarVista(true);
        this.error = err.error?.detail || 'Error al crear la seña';
      }
    });
  }

  editarSenaActual(): void {
    if (!this.senaActual) return;
    this.nuevaSenaTexto = this.senaActual.nombre;
    this.editandoSenaId = this.senaActual.id;
    this.mostrarInputSena = true;
  }

  cancelarEdicionSena(): void {
    this.finalizarEdicionSena();
  }

  private finalizarEdicionSena(): void {
    this.mostrarInputSena = false;
    this.nuevaSenaTexto = '';
    this.editandoSenaId = null;
    this.error = null;
  }

  async eliminarSena(sena: SenaCategoria): Promise<void> {
    if (!this.categoriaSeleccionada) return;

    if (!await this.alertas.confirmar({ titulo: `¿Eliminar la seña "${sena.nombre}"? Esto no borra los videos ya grabados.`, peligro: true })) return;

    this.senaCategoriaService.eliminarSena(this.categoriaSeleccionada.id, sena.id).pipe(
      takeUntil(this.destroy$)
    ).subscribe({
      next: () => {
          this.refrescarVista(true);
        const indice = this.senasDisponibles.findIndex(s => s.id === sena.id);
        if (indice >= 0) this.senasDisponibles.splice(indice, 1);

        if (this.senaActual?.id === sena.id) {
          this.videosCapturados = 0;
          if (this.senasDisponibles.length > 0) {
            this.indiceSenaActual = 0;
            this.senaActual = this.senasDisponibles[0];
            this.sincronizarConteo();
          } else {
            this.senaActual = null;
            this.indiceSenaActual = 0;
            this.mostrarInputSena = true;
          }
          this.actualizarUrlReferencia();
        }

        this.alertas.exito(`Seña "${sena.nombre}" eliminada`);
      },
      error: (err) => {
          this.refrescarVista(true);
        this.error = err.error?.detail || 'Error al eliminar la seña';
      }
    });
  }

  async iniciarCamara(): Promise<void> {
    if (this.iniciandoCamara || this.camaraActiva) return;

    this.iniciandoCamara = true;
    this.mensaje = 'Iniciando cámara y preparando el detector de manos...';
    this.error = null;

    this.prepararAudio();

    const detectorListo = this.handDetectionService.precargar();
    detectorListo.catch(() => { });

    try {
      const constraints = {
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          frameRate: { ideal: 30, max: 30 },
          facingMode: 'user'
        },
        audio: false
      };

      this.streamOriginal = await navigator.mediaDevices.getUserMedia(constraints);

      if (this.destruido) {
        this.streamOriginal.getTracks().forEach(track => track.stop());
        this.streamOriginal = null;
        return;
      }

      const video = this.videoElement.nativeElement;
      const canvas = this.canvasElement.nativeElement;

      video.srcObject = this.streamOriginal;

      await new Promise<void>((resolve, reject) => {
        if (video.readyState >= 2) {
          resolve();
          return;
        }

        const timeout = setTimeout(() => {
          reject(new Error('Timeout esperando metadata del video'));
        }, 5000);

        video.onloadedmetadata = () => {
          clearTimeout(timeout);
          resolve();
        };

        video.onerror = () => {
          clearTimeout(timeout);
          reject(new Error('Error cargando video'));
        };
      });

      canvas.width = video.videoWidth || 640;
      canvas.height = video.videoHeight || 480;

      await video.play();
      await detectorListo;

      if (this.destruido) {
        this.streamOriginal?.getTracks().forEach(track => track.stop());
        this.streamOriginal = null;
        return;
      }

      this.handDetectionService.setDibujarLandmarks(true);

      await this.handDetectionService.iniciarDeteccion(
        video,
        canvas,
        (results: Results) => this.onHandsDetected(results)
      );

      this.camaraActiva = true;
      this.deteccionActiva = true;
      this.fase = 'posicionando';
      this.posicionOk = false;
      this.posicionOkDesde = 0;
      this.progresoEstabilidad = 0;
      this.mensaje = this.modoAutomatico
        ? 'Cámara iniciada. Ubícate según la guía: al ponerse verde comenzará la cuenta regresiva. Cada toma guarda 2 videos (espejo + original)'
        : 'Cámara iniciada. Ubícate según la guía y pulsa "Grabar Video"';
      this.error = null;

    } catch (error) {
      console.error('Error iniciando cámara:', error);

      this.streamOriginal?.getTracks().forEach(track => track.stop());
      this.streamOriginal = null;

      this.error = error instanceof DOMException
        ? 'No se pudo acceder a la cámara. Asegúrate de permitir el acceso.'
        : 'No se pudo iniciar el detector de manos. Revisa tu conexión y recarga la página.';
      this.mensaje = null;
      this.camaraActiva = false;
      this.fase = 'inactiva';
    } finally {
      this.iniciandoCamara = false;
    }
  }

  onHandsDetected(results: Results): void {
    if (this.destruido) return;

    if (this.filtroPrivacidadActivo) {
      this.privacyFilter.actualizarMascara(results);
    }

    const teniaMano = this.manoDetectada;
    const manosPrevias = this.numeroManos;

    this.manoDetectada = this.handDetectionService.verificarManoDetectada(results);
    this.numeroManos = results.multiHandLandmarks?.length || 0;

    if (this.grabando) {
      this.framesTotalesGrabacion++;
      if (this.manoDetectada) {
        this.framesConManoGrabacion++;
      }
    }

    const cambio = teniaMano !== this.manoDetectada || manosPrevias !== this.numeroManos;

    if (this.manoDetectada && !teniaMano && this.fase === 'posicionando' && !this.enProceso && this.senaActual) {
      this.mensaje = `Mano detectada. Listo para grabar "${this.senaActual.nombre}"`;
    }

    this.evaluarFases(results);
    this.refrescarVista(cambio);
  }

  private posicionCorrecta(results: Results): boolean {
    const manos = results.multiHandLandmarks ?? [];
    if (manos.length === 0) return false;
    if (!this.handDetectionService.verificarManoDetectada(results)) return false;

    return manos.every(mano =>
      mano.every(p => p.x > 0.03 && p.x < 0.97 && p.y > 0.03 && p.y < 0.97)
    );
  }

  private puedeAutoGrabar(): boolean {
    return !this.grabando
      && !this.enProceso
      && !this.loteTerminando
      && !this.cooldownActivo
      && !!this.senaActual
      && this.pendientesSubida === 0
      && this.totalContado() < this.metaVideos;
  }

  private evaluarFases(results: Results): void {
    if (!this.camaraActiva) return;

    const ok = this.posicionCorrecta(results);

    if (this.fase === 'posicionando') {
      this.posicionOk = ok;

      if (!this.modoAutomatico || !this.puedeAutoGrabar() || !ok) {
        this.posicionOkDesde = 0;
        this.progresoEstabilidad = 0;
        return;
      }

      if (!this.posicionOkDesde) {
        this.posicionOkDesde = Date.now();
      }

      const transcurrido = Date.now() - this.posicionOkDesde;
      this.progresoEstabilidad = Math.min(100, Math.round((transcurrido / this.MS_POSICION_ESTABLE) * 100));

      if (transcurrido >= this.MS_POSICION_ESTABLE) {
        this.posicionOkDesde = 0;
        this.progresoEstabilidad = 0;
        this.ngZone.run(() => this.iniciarCuenta(true));
      }
      return;
    }

    if (this.fase === 'cuenta' && this.cuentaAutomatica) {
      if (ok) {
        this.framesSinPosicion = 0;
      } else {
        this.framesSinPosicion++;
        if (this.framesSinPosicion > this.MAX_FRAMES_SIN_POSICION) {
          this.ngZone.run(() => this.cancelarCuenta());
        }
      }
    }
  }

  private iniciarCuenta(automatica: boolean): void {
    if (this.fase === 'cuenta' || this.grabando || this.enProceso || this.loteTerminando) return;

    this.limpiarTimerCuenta();
    this.cuentaAutomatica = automatica;
    this.cuentaEsLote = this.modoLote;
    this.framesSinPosicion = 0;
    this.cuenta = this.SEGUNDOS_CUENTA;
    this.fase = 'cuenta';
    this.handDetectionService.setDibujarLandmarks(false);
    this.mensaje = this.cuentaEsLote
      ? `Prepárate: grabarás un lote de ${this.clipsPorLote} clips de ${this.maxTiempoGrabacion} s de la seña "${this.senaActual?.nombre}". Haz la seña una vez por clip`
      : `Prepárate para hacer la seña "${this.senaActual?.nombre}" (se guardarán 2 videos: espejo + original)`;

    if (!this.cuentaEsLote && !this.prepararToma()) {
      this.error = 'Error al preparar la grabación. Intenta nuevamente.';
      this.volverAPosicionando();
      return;
    }

    this.timerCuenta = setInterval(() => {
      this.cuenta--;
      if (this.cuenta <= 0) {
        this.limpiarTimerCuenta();
        if (this.cuentaEsLote) {
          this.comenzarLote();
        } else {
          this.comenzarGrabacion();
        }
      }
    }, 1000);
  }

  private limpiarTimerCuenta(): void {
    if (this.timerCuenta) {
      clearInterval(this.timerCuenta);
      this.timerCuenta = null;
    }
  }

  cancelarCuenta(): void {
    this.limpiarTimerCuenta();
    this.descartarTomaPreparada();
    this.volverAPosicionando();
  }

  private volverAPosicionando(): void {
    this.fase = this.camaraActiva ? 'posicionando' : 'inactiva';
    this.cuenta = this.SEGUNDOS_CUENTA;
    this.posicionOk = false;
    this.posicionOkDesde = 0;
    this.framesSinPosicion = 0;
    this.progresoEstabilidad = 0;
    this.handDetectionService.setDibujarLandmarks(true);
    this.handDetectionService.setIntervaloMinimoEnvio(0);
  }

  private activarCooldown(): void {
    this.cooldownActivo = true;
    if (this.temporizadorCooldown) {
      clearTimeout(this.temporizadorCooldown);
    }
    this.temporizadorCooldown = setTimeout(() => {
      this.cooldownActivo = false;
      this.temporizadorCooldown = null;
    }, this.COOLDOWN_MS);
  }

  detenerCamara(): void {
    this.limpiarTimerCuenta();

    if (this.grabando) {
      this.detenerGrabacion();
    } else {
      this.descartarTomaPreparada();
    }

    this.handDetectionService.setIntervaloMinimoEnvio(0);
    this.handDetectionService.detenerDeteccion().catch(() => { });
    this.handDetectionService.setDibujarLandmarks(true);

    this.privacyFilter.detenerRender();
    this.privacyFilter.reiniciar();

    if (this.streamOriginal) {
      this.streamOriginal.getTracks().forEach((track: any) => {
        track.stop();
      });
      this.streamOriginal = null;
    }

    if (this.videoElement && this.videoElement.nativeElement) {
      const video = this.videoElement.nativeElement;
      video.pause();
      video.srcObject = null;
    }

    this.camaraActiva = false;
    this.deteccionActiva = false;
    this.manoDetectada = false;
    this.numeroManos = 0;
    this.fase = 'inactiva';
    this.posicionOk = false;
    this.posicionOkDesde = 0;
    this.framesSinPosicion = 0;
    this.progresoEstabilidad = 0;
    this.mensaje = 'Cámara detenida correctamente';
  }

  private validarParaGrabar(requiereMano: boolean): boolean {
    if (!this.categoriaSeleccionada) {
      this.error = 'Primero selecciona una categoría';
      return false;
    }

    if (!this.camaraActiva) {
      this.error = 'Primero inicia la cámara';
      return false;
    }

    if (requiereMano && !this.manoDetectada) {
      this.error = 'No se detecta ninguna mano. Coloca tu mano frente a la cámara';
      return false;
    }

    if (!this.senaActual) {
      this.error = 'Primero ingresa o selecciona una seña';
      return false;
    }

    if (this.totalContado() >= this.metaVideos) {
      this.error = `Ya alcanzaste la meta de ${this.metaVideos} videos para "${this.senaActual.nombre}"`;
      return false;
    }

    return true;
  }

  iniciarGrabacion(): void {
    if (this.grabando || this.enProceso || this.loteTerminando || this.fase === 'cuenta') return;
    if (!this.validarParaGrabar(true)) return;
    this.iniciarCuenta(false);
  }

  iniciarGrabacionDirecta(): void {
    if (this.grabando || this.enProceso || this.loteTerminando) return;
    if (!this.validarParaGrabar(true)) return;
    this.comenzarGrabacion();
  }

  private crearStreamEspejo(usaFiltro: boolean): MediaStream {
    const videoOriginal = this.videoElement.nativeElement;
    let fuente: HTMLVideoElement = videoOriginal;

    if (usaFiltro) {
      this.privacyFilter.iniciarRender(videoOriginal);
      this.streamFuenteEspejo = this.privacyFilter.obtenerStream(30);

      const videoFiltrado = document.createElement('video');
      videoFiltrado.muted = true;
      videoFiltrado.playsInline = true;
      videoFiltrado.autoplay = true;
      videoFiltrado.srcObject = this.streamFuenteEspejo;
      videoFiltrado.play().catch(() => { });

      this.videoFuenteEspejo = videoFiltrado;
      fuente = videoFiltrado;
    }

    const canvas = document.createElement('canvas');
    canvas.width = videoOriginal.videoWidth || 640;
    canvas.height = videoOriginal.videoHeight || 480;

    const ctx = canvas.getContext('2d', { alpha: false });
    if (!ctx) {
      throw new Error('No se pudo crear el contexto 2D para la grabación');
    }

    this.canvasEspejo = canvas;

    const dibujar = () => {
      if (fuente.readyState >= 2) {
        ctx.setTransform(-1, 0, 0, 1, canvas.width, 0);
        ctx.drawImage(fuente, 0, 0, canvas.width, canvas.height);
        ctx.setTransform(1, 0, 0, 1, 0, 0);
      }
      this.rafEspejo = requestAnimationFrame(dibujar);
    };

    this.ngZone.runOutsideAngular(() => dibujar());

    return canvas.captureStream(30);
  }

  private liberarEspejo(): void {
    if (this.rafEspejo !== null) {
      cancelAnimationFrame(this.rafEspejo);
      this.rafEspejo = null;
    }

    this.streamCaptura?.getTracks?.().forEach((t: any) => t.stop());

    if (this.videoFuenteEspejo) {
      this.videoFuenteEspejo.pause();
      this.videoFuenteEspejo.srcObject = null;
      this.videoFuenteEspejo = null;
    }

    this.streamFuenteEspejo?.getTracks().forEach(t => t.stop());
    this.streamFuenteEspejo = null;

    this.canvasEspejo = null;
    this.streamCaptura = null;
  }

  /**
   * Genera una versión horizontalmente volteada del video grabado.
   * La grabación normal ya sale espejada (selfie), así que voltearla
   * de nuevo produce la versión en "posición original" (para entrenar
   * con la otra mano).
   */
  private generarEspejoBlob(videoBlob: Blob, mimeType: string): Promise<Blob> {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(videoBlob);
      const video = document.createElement('video');
      video.muted = true;
      video.playsInline = true;
      video.preload = 'auto';
      video.src = url;

      const cleanup = () => {
        URL.revokeObjectURL(url);
        video.src = '';
      };

      video.onloadedmetadata = () => {
        const canvas = document.createElement('canvas');
        canvas.width = video.videoWidth || 640;
        canvas.height = video.videoHeight || 480;

        const ctx = canvas.getContext('2d', { alpha: false });
        if (!ctx) {
          cleanup();
          reject(new Error('No se pudo crear el contexto 2D'));
          return;
        }

        const stream = canvas.captureStream(30);
        let rec: any;
        try {
          rec = new (window as any).MediaRecorder(stream, {
            mimeType,
            videoBitsPerSecond: 1500000
          });
        } catch (e) {
          cleanup();
          reject(e);
          return;
        }

        const chunks: Blob[] = [];
        rec.ondataavailable = (event: any) => {
          if (event.data && event.data.size > 0) chunks.push(event.data);
        };
        rec.onstop = () => {
          cleanup();
          if (chunks.length === 0) {
            reject(new Error('No se capturó la versión espejo'));
            return;
          }
          resolve(new Blob(chunks, { type: mimeType }));
        };

        const dibujar = () => {
          if (video.ended || video.paused) {
            try { rec.stop(); } catch { }
            return;
          }
          ctx.setTransform(-1, 0, 0, 1, canvas.width, 0);
          ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
          ctx.setTransform(1, 0, 0, 1, 0, 0);
          requestAnimationFrame(dibujar);
        };

        video.play()
          .then(() => {
            rec.start(500);
            requestAnimationFrame(dibujar);
          })
          .catch((err) => {
            try { rec.stop(); } catch { }
            cleanup();
            reject(err);
          });
      };

      video.onerror = () => {
        cleanup();
        reject(new Error('Error reproduciendo el video para generar el espejo'));
      };
    });
  }

  // ---------------------------------------------------------------
  // COLA DE VERSIONES "ORIGINAL" (se generan de una en una)
  // ---------------------------------------------------------------

  private encolarEspejo(item: ItemEspejo): void {
    this.colaEspejos.push(item);
    this.actualizarPendientes();
    this.procesarEspejos();
  }

  private procesarEspejos(): void {
    if (this.destruido || this.espejoEnCurso || this.loteBloqueaSubida) return;

    const item = this.colaEspejos.shift();
    if (!item) return;

    this.espejoEnCurso = item;
    this.actualizarPendientes();

    this.generarEspejoBlob(item.blob, item.mimeType)
      .then(espejo => {
        if (this.destruido) return;
        this.encolarVideo(espejo, item.sena, item.porcentajeMano, item.sufijo, item.datasetId);
      })
      .catch(err => console.warn('No se pudo generar la versión original:', err))
      .finally(() => {
        this.espejoEnCurso = null;
        this.actualizarPendientes();
        this.ngZone.run(() => {
          this.procesarEspejos();
          if (!this.destruido && this.colaEspejos.length === 0) {
            this.sincronizarConteo();
          }
          this.refrescarVista(true);
        });
      });
  }

  private prepararToma(): boolean {
    if (this.tomaPreparada) return true;

    const usaFiltro = this.filtroPrivacidadActivo;

    try {
      this.streamCaptura = this.crearStreamEspejo(usaFiltro);

      const streamLocal = this.streamCaptura;
      const mimeType = this.obtenerMejorMimeType();

      const recorder = new (window as any).MediaRecorder(streamLocal, {
        mimeType: mimeType,
        videoBitsPerSecond: 1500000
      });

      const chunks: Blob[] = [];
      let finalizado = false;

      const finalizar = () => {
        if (finalizado) return;
        finalizado = true;

        if (this.timeoutSeguridadStop) {
          clearTimeout(this.timeoutSeguridadStop);
          this.timeoutSeguridadStop = null;
        }
        this.finalizarActual = null;

        this.liberarEspejo();
        if (usaFiltro) {
          this.privacyFilter.detenerRender();
        }

        this.mediaRecorder = null;
        this.tomaPreparada = false;
        this.grabando = false;

        if (chunks.length === 0) {
          this.error = 'No se capturaron datos de video';
          this.enProceso = false;
          this.activarCooldown();
          this.volverAPosicionando();
          return;
        }

        this.porcentajeManoUltimaToma = this.framesTotalesGrabacion > 0
          ? Math.round((this.framesConManoGrabacion / this.framesTotalesGrabacion) * 100)
          : 0;

        const blob = new Blob(chunks, { type: mimeType });

        this.reemplazarPreview(blob);
        this.guardarVideo(blob); // versión espejo (la vista en pantalla)

        // Genera la versión "original" (sin voltear) en segundo plano.
        const senaGuardada = this.senaActual;
        const datasetIdGuardado = this.categoriaDatasetId;
        const porcentajeMano = this.porcentajeManoUltimaToma;

        this.generarEspejoBlob(blob, mimeType)
          .then(espejoBlob => {
            if (this.destruido || !senaGuardada || datasetIdGuardado === null) return;
            if (this.senaActual?.id !== senaGuardada.id) return; // cambió de seña
            this.encolarVideo(espejoBlob, senaGuardada, porcentajeMano, '_ORIGINAL', datasetIdGuardado);
          })
          .catch(err => console.warn('No se pudo generar la versión original:', err));

        this.enProceso = false;
        this.activarCooldown();
        this.volverAPosicionando();
      };

      recorder.ondataavailable = (event: any) => {
        if (event.data && event.data.size > 0) {
          chunks.push(event.data);
        }
      };

      recorder.onstop = () => {
        this.ngZone.run(finalizar);
      };

      this.mediaRecorder = recorder;
      this.recordedChunks = chunks;
      this.finalizarActual = finalizar;
      this.usaFiltroPreparado = usaFiltro;
      this.tomaPreparada = true;
      this.tomaPreparadaEn = performance.now();

      this.handDetectionService.setIntervaloMinimoEnvio(
        usaFiltro ? this.MS_ENVIO_TOMA_CON_FILTRO : this.MS_ENVIO_TOMA_SIN_FILTRO
      );

      return true;

    } catch (error) {
      console.error('Error preparando grabación:', error);
      this.descartarTomaPreparada();
      this.liberarEspejo();
      if (usaFiltro) {
        this.privacyFilter.detenerRender();
      }
      this.streamCaptura = null;
      return false;
    }
  }

  private descartarTomaPreparada(): void {
    if (this.timerArranque) {
      clearTimeout(this.timerArranque);
      this.timerArranque = null;
    }

    if (this.timerRespaldoInicio) {
      clearTimeout(this.timerRespaldoInicio);
      this.timerRespaldoInicio = null;
    }

    if (!this.tomaPreparada) return;

    const rec = this.mediaRecorder;
    if (rec) {
      rec.ondataavailable = null;
      rec.onstop = null;
      rec.onstart = null;
      try {
        if (rec.state !== 'inactive') rec.stop();
      } catch { }
    }

    this.liberarEspejo();
    if (this.usaFiltroPreparado) {
      this.privacyFilter.detenerRender();
    }

    this.streamCaptura = null;
    this.mediaRecorder = null;
    this.recordedChunks = [];
    this.finalizarActual = null;
    this.tomaPreparada = false;
  }

  private comenzarGrabacion(): void {
    if (this.grabando || this.enProceso) return;

    if (!this.validarParaGrabar(false)) {
      this.descartarTomaPreparada();
      this.volverAPosicionando();
      return;
    }

    if (!this.prepararToma()) {
      this.error = 'Error al iniciar la grabación. Intenta nuevamente.';
      this.volverAPosicionando();
      return;
    }

    const sena = this.senaActual!;

    this.enProceso = true;
    this.grabando = true;
    this.fase = 'grabando';
    this.handDetectionService.setDibujarLandmarks(false);
    this.tiempoGrabacion = 0;
    this.error = null;

    const calentamiento = performance.now() - this.tomaPreparadaEn;
    const espera = Math.max(0, this.MS_CALENTAMIENTO_MIN - calentamiento);

    if (this.timerArranque) clearTimeout(this.timerArranque);
    this.timerArranque = setTimeout(() => {
      this.timerArranque = null;
      this.arrancarRecorder(sena);
    }, espera);
  }

  private arrancarRecorder(sena: SenaCategoria): void {
    if (!this.grabando || !this.mediaRecorder) return;

    try {
      this.framesTotalesGrabacion = 0;
      this.framesConManoGrabacion = 0;

      let temporizadorIniciado = false;
      const iniciarTemporizador = () => {
        if (temporizadorIniciado || !this.grabando) return;
        temporizadorIniciado = true;
        if (this.timerRespaldoInicio) {
          clearTimeout(this.timerRespaldoInicio);
          this.timerRespaldoInicio = null;
        }
        this.tiempoInicio = performance.now();
        this.actualizarTemporizador();
      };

      this.mediaRecorder.onstart = () => {
        this.ngZone.run(iniciarTemporizador);
      };

      this.mediaRecorder.start(500);

      this.timerRespaldoInicio = setTimeout(() => {
        this.timerRespaldoInicio = null;
        this.ngZone.run(iniciarTemporizador);
      }, this.MS_RESPALDO_INICIO);

      this.mensaje = `Grabando "${sena.nombre}"...`;
      this.refrescarVista(true);
    } catch (error) {
      console.error('Error iniciando grabación:', error);
      this.descartarTomaPreparada();
      this.error = 'Error al iniciar la grabación. Intenta nuevamente.';
      this.grabando = false;
      this.enProceso = false;
      this.volverAPosicionando();
    }
  }

  // ---------------------------------------------------------------
  // LOTES
  // ---------------------------------------------------------------

  private comenzarLote(): void {
    if (this.grabando || this.enProceso || this.loteTerminando) return;

    if (!this.validarParaGrabar(false)) {
      this.volverAPosicionando();
      return;
    }

    const sena = this.senaActual!;
    const usaFiltro = this.filtroPrivacidadActivo;

    // Cada clip genera 2 videos (espejo + original)
    const restantes = this.metaVideos - this.totalContado();
    const objetivo = Math.min(this.clipsPorLote, Math.ceil(restantes / 2));
    if (objetivo <= 0) {
      this.error = `Ya alcanzaste la meta de ${this.metaVideos} videos para "${sena.nombre}"`;
      this.volverAPosicionando();
      return;
    }

    try {
      this.streamCaptura = this.crearStreamEspejo(usaFiltro);
    } catch (error) {
      console.error('Error preparando el lote:', error);
      this.liberarEspejo();
      if (usaFiltro) {
        this.privacyFilter.detenerRender();
      }
      this.error = 'Error al iniciar la grabación por lotes. Intenta nuevamente.';
      this.volverAPosicionando();
      return;
    }

    this.usaFiltroPreparado = usaFiltro;
    this.loteSena = sena;
    this.loteId = Date.now().toString(36);
    this.clipsObjetivoLote = objetivo;
    this.clipsCompletadosLote = 0;
    this.clipsEncoladosLote = 0;
    this.clipsDescartadosLote = 0;
    this.progresoClipLote = 0;
    this.recordersCerrandose = 0;

    this.loteActivo = true;
    this.enProceso = true;
    this.grabando = true;
    this.fase = 'grabando';
    this.tiempoGrabacion = 0;
    this.error = null;

    this.handDetectionService.setDibujarLandmarks(false);
    this.handDetectionService.setIntervaloMinimoEnvio(
      usaFiltro ? this.MS_ENVIO_TOMA_CON_FILTRO : this.MS_ENVIO_TOMA_SIN_FILTRO
    );

    this.mensaje = `Lote de ${objetivo} clips de "${sena.nombre}": haz la seña una vez por clip`;

    if (this.timerArranque) clearTimeout(this.timerArranque);
    this.timerArranque = setTimeout(() => {
      this.timerArranque = null;
      this.arrancarLote();
    }, this.MS_CALENTAMIENTO_MIN);
  }

  private arrancarLote(): void {
    if (!this.loteActivo || !this.streamCaptura) return;

    this.inicioLoteMs = performance.now();
    this.iniciarProgresoLote();
    this.pitido(880, 0.15);
    this.iniciarClipLote();
    this.refrescarVista(true);
  }

  private iniciarProgresoLote(): void {
    this.limpiarTemporizadorGrabacion();

    this.intervaloGrabacion = setInterval(() => {
      if (!this.loteActivo) {
        this.limpiarTemporizadorGrabacion();
        return;
      }

      const transcurrido = (performance.now() - this.inicioLoteMs) / 1000;
      const enClip = transcurrido - this.clipsCompletadosLote * this.maxTiempoGrabacion;
      const acotado = Math.max(0, Math.min(this.maxTiempoGrabacion, enClip));

      this.tiempoGrabacion = Math.floor(acotado * 10) / 10;
      this.progresoClipLote = Math.round((acotado / this.maxTiempoGrabacion) * 100);
    }, 100);
  }

  private iniciarClipLote(): void {
    if (!this.loteActivo || !this.streamCaptura || !this.loteSena) return;

    const sena = this.loteSena;
    const loteId = this.loteId;
    const numero = this.clipsCompletadosLote + 1;
    const mimeType = this.obtenerMejorMimeType();

    let recorder: any;
    try {
      recorder = new (window as any).MediaRecorder(this.streamCaptura, {
        mimeType: mimeType,
        videoBitsPerSecond: 1500000
      });
    } catch (error) {
      console.error('Error creando el grabador del clip:', error);
      this.error = 'Error al grabar el lote. Se guardan los clips ya grabados.';
      this.finalizarLote();
      return;
    }

    const chunks: Blob[] = [];

    recorder.ondataavailable = (event: any) => {
      if (event.data && event.data.size > 0) {
        chunks.push(event.data);
      }
    };

    recorder.onstop = () => {
      this.ngZone.run(() => {
        this.recordersCerrandose = Math.max(0, this.recordersCerrandose - 1);
        this.procesarClipLote(chunks, mimeType, numero, recorder.porcentajeMano ?? 0, sena, loteId);
        this.intentarCerrarLote();
      });
    };

    this.framesTotalesGrabacion = 0;
    this.framesConManoGrabacion = 0;
    this.recorderClip = recorder;

    try {
      recorder.start(500);
    } catch (error) {
      console.error('Error iniciando el clip:', error);
      this.recorderClip = null;
      this.error = 'Error al grabar el lote. Se guardan los clips ya grabados.';
      this.finalizarLote();
      return;
    }

    const finObjetivo = this.inicioLoteMs + numero * this.maxTiempoGrabacion * 1000;
    const espera = Math.max(0, finObjetivo - performance.now());

    if (this.timerClipLote) clearTimeout(this.timerClipLote);
    this.timerClipLote = setTimeout(() => {
      this.timerClipLote = null;
      this.ngZone.run(() => this.cerrarClipLote());
    }, espera);
  }

  private calcularPorcentajeMano(): number {
    return this.framesTotalesGrabacion > 0
      ? Math.round((this.framesConManoGrabacion / this.framesTotalesGrabacion) * 100)
      : 0;
  }

  private cerrarClipLote(): void {
    if (!this.loteActivo) return;

    const rec = this.recorderClip;
    this.recorderClip = null;
    this.clipsCompletadosLote++;

    if (rec) {
      rec.porcentajeMano = this.calcularPorcentajeMano();
      this.recordersCerrandose++;
      try {
        if (rec.state !== 'inactive') {
          rec.stop();
        } else {
          this.recordersCerrandose--;
        }
      } catch (error) {
        console.error('Error deteniendo el clip:', error);
        this.recordersCerrandose--;
      }
    }

    if (this.clipsCompletadosLote >= this.clipsObjetivoLote) {
      this.pitido(660, 0.3);
      this.finalizarLote();
      return;
    }

    this.pitido(880, 0.1);
    this.progresoClipLote = 0;
    this.tiempoGrabacion = 0;
    this.iniciarClipLote();
  }

  private procesarClipLote(
    chunks: Blob[],
    mimeType: string,
    numero: number,
    porcentaje: number,
    sena: SenaCategoria,
    loteId: string
  ): void {
    if (this.destruido) return;

    if (chunks.length === 0 || porcentaje < this.MIN_PORCENTAJE_MANO_CLIP) {
      this.clipsDescartadosLote++;
      this.mensaje = `Clip ${numero} descartado: tu mano se vio solo el ${porcentaje}% del tiempo (mínimo ${this.MIN_PORCENTAJE_MANO_CLIP}%)`;
      return;
    }

    const blob = new Blob(chunks, { type: mimeType });
    this.reemplazarPreview(blob);
    this.clipsEncoladosLote++;

    // Versión espejo (la que se ve en pantalla)
    this.encolarVideo(blob, sena, porcentaje, `_L${loteId}_${numero}`);

    // Versión original (sin voltear), generada de una en una al terminar el lote
    this.encolarEspejo({
      blob,
      mimeType,
      sena,
      porcentajeMano: porcentaje,
      sufijo: `_L${loteId}_${numero}_ORIGINAL`,
      datasetId: this.categoriaDatasetId
    });
  }

  private detenerLote(): void {
    if (!this.loteActivo) return;

    const rec = this.recorderClip;
    this.recorderClip = null;

    if (rec) {
      rec.ondataavailable = null;
      rec.onstop = null;
      try {
        if (rec.state !== 'inactive') rec.stop();
      } catch { }
    }

    this.finalizarLote();
  }

  private finalizarLote(): void {
    this.loteActivo = false;
    this.grabando = false;
    this.loteTerminando = true;

    this.limpiarTemporizadorGrabacion();

    if (this.timerArranque) {
      clearTimeout(this.timerArranque);
      this.timerArranque = null;
    }

    if (this.timeoutSeguridadStop) {
      clearTimeout(this.timeoutSeguridadStop);
    }
    this.timeoutSeguridadStop = setTimeout(() => {
      this.timeoutSeguridadStop = null;
      this.recordersCerrandose = 0;
      this.ngZone.run(() => this.intentarCerrarLote());
    }, this.MS_SEGURIDAD_CIERRE_LOTE);

    this.mensaje = 'Lote finalizado, procesando clips...';
    this.intentarCerrarLote();
  }

  private intentarCerrarLote(): void {
    if (!this.loteTerminando || this.recordersCerrandose > 0) return;

    if (this.timeoutSeguridadStop) {
      clearTimeout(this.timeoutSeguridadStop);
      this.timeoutSeguridadStop = null;
    }

    this.loteTerminando = false;

    this.liberarEspejo();
    if (this.usaFiltroPreparado) {
      this.privacyFilter.detenerRender();
    }
    this.usaFiltroPreparado = false;

    this.enProceso = false;
    this.progresoClipLote = 0;
    this.tiempoGrabacion = 0;
    this.loteSena = null;

    if (this.destruido) return;

    let texto = `Lote terminado: ${this.clipsEncoladosLote} clips (${this.clipsEncoladosLote * 2} videos: espejo + original) en cola de subida`;
    if (this.clipsDescartadosLote > 0) {
      texto += ` | ${this.clipsDescartadosLote} descartados por poca mano visible (< ${this.MIN_PORCENTAJE_MANO_CLIP}%)`;
    }
    this.mensaje = texto;

    this.activarCooldown();
    this.volverAPosicionando();
    this.procesarCola();
    this.procesarEspejos();
    this.refrescarVista(true);
  }

  private prepararAudio(): void {
    try {
      const Ctx = (window as any).AudioContext || (window as any).webkitAudioContext;
      if (!Ctx) return;
      if (!this.audioCtx) {
        this.audioCtx = new Ctx();
      }
      if (this.audioCtx && this.audioCtx.state === 'suspended') {
        this.audioCtx.resume().catch(() => { });
      }
    } catch { }
  }

  private pitido(frecuencia: number = 880, duracionSegundos: number = 0.1): void {
    try {
      this.prepararAudio();
      const ctx = this.audioCtx;
      if (!ctx) return;

      const oscilador = ctx.createOscillator();
      const ganancia = ctx.createGain();
      oscilador.frequency.value = frecuencia;
      ganancia.gain.value = 0.05;
      oscilador.connect(ganancia);
      ganancia.connect(ctx.destination);
      oscilador.start();
      oscilador.stop(ctx.currentTime + duracionSegundos);
    } catch { }
  }

  private reemplazarPreview(blob: Blob): void {
    this.liberarPreview();
    this.videoPreviewObjectUrl = URL.createObjectURL(blob);
    this.videoPreviewUrl = this.sanitizer.bypassSecurityTrustUrl(this.videoPreviewObjectUrl);
  }

  private liberarPreview(): void {
    if (this.videoPreviewObjectUrl) {
      URL.revokeObjectURL(this.videoPreviewObjectUrl);
      this.videoPreviewObjectUrl = null;
    }
    this.videoPreviewUrl = null;
  }

  private actualizarTemporizador(): void {
    this.limpiarTemporizadorGrabacion();

    this.intervaloGrabacion = setInterval(() => {
      if (!this.grabando) {
        this.limpiarTemporizadorGrabacion();
        return;
      }

      const tiempoTranscurrido = (performance.now() - this.tiempoInicio) / 1000;
      this.tiempoGrabacion = Math.min(this.maxTiempoGrabacion, Math.floor(tiempoTranscurrido * 10) / 10);
    }, 200);

    this.timeoutFinGrabacion = setTimeout(() => {
      this.timeoutFinGrabacion = null;
      this.detenerGrabacion();
    }, this.maxTiempoGrabacion * 1000);
  }

  private limpiarTemporizadorGrabacion(): void {
    if (this.intervaloGrabacion) {
      clearInterval(this.intervaloGrabacion);
      this.intervaloGrabacion = null;
    }
    if (this.timeoutFinGrabacion) {
      clearTimeout(this.timeoutFinGrabacion);
      this.timeoutFinGrabacion = null;
    }
    if (this.timerClipLote) {
      clearTimeout(this.timerClipLote);
      this.timerClipLote = null;
    }
  }

  private obtenerMejorMimeType(): string {
    const mp4 = ['video/mp4;codecs=avc1', 'video/mp4;codecs=h264', 'video/mp4'];
    const webm = ['video/webm;codecs=vp8', 'video/webm;codecs=vp9', 'video/webm'];
    const tipos = this.PREFERIR_MP4 ? [...mp4, ...webm] : [...webm, ...mp4];

    const MediaRecorder = (window as any).MediaRecorder;

    if (MediaRecorder && MediaRecorder.isTypeSupported) {
      for (const tipo of tipos) {
        if (MediaRecorder.isTypeSupported(tipo)) {
          return tipo;
        }
      }
    }

    return 'video/webm';
  }

  detenerGrabacion(): void {
    if (this.loteActivo) {
      this.detenerLote();
      return;
    }

    if (!this.grabando) return;

    this.grabando = false;
    this.limpiarTemporizadorGrabacion();

    if (this.timerRespaldoInicio) {
      clearTimeout(this.timerRespaldoInicio);
      this.timerRespaldoInicio = null;
    }

    const rec = this.mediaRecorder;

    if (rec && rec.state !== 'inactive') {
      try {
        rec.stop();

        if (this.timeoutSeguridadStop) {
          clearTimeout(this.timeoutSeguridadStop);
        }
        this.timeoutSeguridadStop = setTimeout(() => {
          this.timeoutSeguridadStop = null;
          this.finalizarActual?.();
        }, 3000);
      } catch (error) {
        console.error('Error deteniendo MediaRecorder:', error);
        this.descartarTomaPreparada();
        this.enProceso = false;
        this.volverAPosicionando();
      }
    } else {
      this.descartarTomaPreparada();
      this.enProceso = false;
      this.volverAPosicionando();
    }

    this.mensaje = 'Grabación finalizada, procesando video (espejo + original)...';
  }

  guardarVideo(videoBlob: Blob): void {
    if (!this.senaActual) return;
    this.encolarVideo(videoBlob, this.senaActual, this.porcentajeManoUltimaToma, '');
  }

  private encolarVideo(
    videoBlob: Blob,
    sena: SenaCategoria,
    porcentajeMano: number,
    sufijoNombre: string,
    datasetIdOverride?: number | null
  ): void {
    const datasetId = datasetIdOverride !== undefined
      ? datasetIdOverride
      : this.categoriaDatasetId;
    if (datasetId === null) return;

    const tipoReal = videoBlob.type.toLowerCase();
    const esMp4 = tipoReal.includes('mp4') || tipoReal.includes('h264') || tipoReal.includes('avc1');
    const extension = esMp4 ? '.mp4' : '.webm';

    this.colaSubida.push({
      blob: videoBlob,
      categoriaId: datasetId,
      senaId: sena.id,
      senaNombre: sena.nombre,
      nombreArchivo: `${sena.nombre}${sufijoNombre}_${Date.now()}${extension}`,
      porcentajeMano: porcentajeMano
    });

    this.actualizarPendientes();
    this.procesarCola();
  }

  private actualizarPendientes(): void {
    this.pendientesSubida = this.colaSubida.length
      + this.enSubida.length
      + this.colaEspejos.length
      + (this.espejoEnCurso ? 1 : 0);
  }

  private pendientesDeSenaActual(): number {
    const id = this.senaActual?.id;
    return this.colaSubida.filter(i => i.senaId === id).length
      + this.enSubida.filter(i => i.senaId === id).length
      + this.colaEspejos.filter(i => i.sena.id === id).length
      + (this.espejoEnCurso?.sena.id === id ? 1 : 0);
  }

  private totalContado(): number {
    return this.videosCapturados + this.pendientesDeSenaActual() + (this.enProceso ? 1 : 0);
  }

  private procesarCola(): void {
    if (this.loteBloqueaSubida) return;

    while (this.enSubida.length < this.MAX_SUBIDAS_SIMULTANEAS && this.colaSubida.length > 0) {
      this.subirSiguiente();
    }
  }

  private subirSiguiente(): void {
    const item = this.colaSubida.shift()!;
    this.enSubida.push(item);
    this.actualizarPendientes();

    const formData = new FormData();
    formData.append('archivo', item.blob, item.nombreArchivo);
    formData.append('categoria_id', item.categoriaId.toString());
    formData.append('sena', item.senaNombre);

    this.capturaService.capturarVideoArchivo(formData).pipe(
      finalize(() => {
        this.enSubida = this.enSubida.filter(i => i !== item);
        this.actualizarPendientes();

        if (this.destruido) return;

        if (this.colaSubida.length > 0) {
          this.procesarCola();
        } else if (this.enSubida.length === 0 && this.colaEspejos.length === 0 && !this.espejoEnCurso) {
          this.sincronizarConteo();
        }
      })
    ).subscribe({
      next: (response) => {
        if (this.destruido) return;

        if (!response.exito) {
          this.error = `Error: ${response.mensaje || 'Error al guardar video'}`;
          return;
        }

        if (item.senaId === this.senaActual?.id) {
          this.videosCapturados++;
        }

        const restantes = Math.max(0, this.metaVideos - this.videosCapturados);
        let texto = `Video ${Math.min(this.videosCapturados, this.metaVideos)}/${this.metaVideos} de "${item.senaNombre}" guardado`;
        texto += ` | Frames: ${response.datos?.frames_extraidos ?? 0}`;
        texto += ` | Mano visible: ${item.porcentajeMano}%`;
        if (restantes > 0) {
          texto += ` | Faltan: ${restantes} videos`;
        }
        this.mensaje = texto;
      },
      error: (err: Error) => {
        if (this.destruido) return;
        this.error = `Error al guardar video de "${item.senaNombre}": ${err.message}`;
      }
    });
  }

  private sincronizarConteo(): void {
    const datasetId = this.categoriaDatasetId;
    const sena = this.senaActual;
    if (datasetId === null || !sena) return;

    this.conteoSub?.unsubscribe();
    this.conteoSub = this.capturaService.obtenerConteoSena(datasetId, sena.nombre).pipe(
      takeUntil(this.destroy$)
    ).subscribe({
      next: (respuesta) => {
        const sinSubidasEnCurso = this.enSubida.length === 0
          && this.colaSubida.length === 0
          && this.colaEspejos.length === 0
          && !this.espejoEnCurso;
        if (respuesta.exito && respuesta.datos && this.senaActual?.id === sena.id && sinSubidasEnCurso) {
          this.videosCapturados = respuesta.datos.total;
        }
      },
      error: () => { }
    });
  }

  private cambiarSena(indice: number): void {
    this.indiceSenaActual = indice;
    this.senaActual = this.senasDisponibles[indice];
    this.videosCapturados = 0;
    this.posicionOkDesde = 0;
    this.progresoEstabilidad = 0;
    this.error = null;
    this.actualizarUrlReferencia();
    this.sincronizarConteo();
  }

  siguienteSena(): void {
    if (this.loteActivo || this.loteTerminando) return;

    if (this.indiceSenaActual < this.senasDisponibles.length - 1) {
      this.cambiarSena(this.indiceSenaActual + 1);
      this.mensaje = `Pasando a: ${this.senaActual!.nombre} (Meta: ${this.metaVideos} videos)`;
    } else {
      this.mensaje = '¡Categoría completa!';
      this.detenerCamara();
    }
  }

  senaAnterior(): void {
    if (this.loteActivo || this.loteTerminando) return;

    if (this.indiceSenaActual > 0) {
      this.cambiarSena(this.indiceSenaActual - 1);
      this.mensaje = `Volviendo a: ${this.senaActual!.nombre}`;
    }
  }

  seleccionarSena(sena: SenaCategoria): void {
    if (this.loteActivo || this.loteTerminando) return;

    const indice = this.senasDisponibles.findIndex(s => s.id === sena.id);
    if (indice >= 0) {
      this.cambiarSena(indice);
      this.mensaje = `Seña seleccionada: ${sena.nombre}`;
    }
  }

  capturaMasiva(cantidad: number): void {
    if (this.modoLote) {
      this.error = 'Desactiva la captura por lotes para usar la captura rápida';
      return;
    }

    if (!this.manoDetectada) {
      this.error = 'Primero coloca tu mano frente a la cámara';
      return;
    }

    const objetivo = Math.min(cantidad, this.metaVideos - this.totalContado());

    if (objetivo <= 0) {
      this.error = `Ya alcanzaste la meta de ${this.metaVideos} videos`;
      return;
    }

    this.modoAutomaticoPrevioACapturaMasiva = this.modoAutomatico;
    this.modoAutomatico = false;
    this.mensaje = `Iniciando captura rápida de ${objetivo} videos...`;

    let iniciados = 0;

    const terminar = () => {
      this.mensaje = `Captura rápida completada: ${iniciados} videos`;
      this.restaurarModoAutomaticoPostCapturaMasiva();
    };

    const paso = () => {
      if (this.destruido) return;

      if (iniciados >= objetivo || !this.camaraActiva || this.totalContado() >= this.metaVideos) {
        terminar();
        return;
      }

      if (this.grabando || this.enProceso || this.cooldownActivo || this.fase === 'cuenta'
        || this.pendientesSubida >= this.MAX_PENDIENTES) {
        setTimeout(paso, 300);
        return;
      }

      if (!this.manoDetectada) {
        terminar();
        return;
      }

      this.iniciarGrabacionDirecta();

      if (!this.grabando) {
        terminar();
        return;
      }

      iniciados++;
      setTimeout(paso, 300);
    };

    paso();
  }

  private restaurarModoAutomaticoPostCapturaMasiva(): void {
    if (this.modoAutomaticoPrevioACapturaMasiva !== null) {
      this.modoAutomatico = this.modoAutomaticoPrevioACapturaMasiva;
      this.modoAutomaticoPrevioACapturaMasiva = null;
    }
  }

  getPorcentajeCompletado(): number {
    return Math.min(100, (this.videosCapturados / this.metaVideos) * 100);
  }

  getMetaAlcanzada(): boolean {
    return this.videosCapturados >= this.metaVideos;
  }

  private limpiarRecursos(): void {
    this.limpiarTemporizadorGrabacion();
    this.limpiarTimerCuenta();

    if (this.timerArranque) {
      clearTimeout(this.timerArranque);
      this.timerArranque = null;
    }

    if (this.timerRespaldoInicio) {
      clearTimeout(this.timerRespaldoInicio);
      this.timerRespaldoInicio = null;
    }

    if (this.timeoutSeguridadStop) {
      clearTimeout(this.timeoutSeguridadStop);
      this.timeoutSeguridadStop = null;
    }
    this.finalizarActual = null;
    this.tomaPreparada = false;
    this.mediaRecorder = null;

    const recClip = this.recorderClip;
    if (recClip) {
      recClip.ondataavailable = null;
      recClip.onstop = null;
      try {
        if (recClip.state !== 'inactive') recClip.stop();
      } catch { }
      this.recorderClip = null;
    }
    this.loteActivo = false;
    this.loteTerminando = false;
    this.loteSena = null;

    if (this.audioCtx) {
      this.audioCtx.close().catch(() => { });
      this.audioCtx = null;
    }

    this.liberarEspejo();

    if (this.streamOriginal) {
      this.streamOriginal.getTracks().forEach((track: any) => track.stop());
      this.streamOriginal = null;
    }

    this.liberarPreview();

    this.recordedChunks = [];
    this.colaSubida = [];
    this.colaEspejos = [];
  }
}