import { Component, OnInit, OnDestroy, AfterViewInit, ViewChild, ElementRef, Input, Output, EventEmitter, ChangeDetectorRef, NgZone } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { AutenticacionService } from '../../../servicios/autenticacion.service';
import { ReconocimientoService, ResultadoReconocimientoVideo } from '../../../servicios/reconocimiento.service';
import { CategoriaService, Categoria } from '../../../servicios/categoria.service';
import { HandDetectionService } from '../../../servicios/hand-detection.service';
import { Subscription, firstValueFrom } from 'rxjs';
import { QueryClient } from '@tanstack/angular-query-experimental';
import { obtenerConfiguracionTiempo, ConfiguracionTiempo, NivelDificultad } from '../../../config/tiempos-practica.config';

type Fase = 'posicionando' | 'cuenta' | 'grabando' | 'procesando' | 'continuo' | 'espera';

@Component({
  selector: 'app-camara-reconocimiento',
  templateUrl: './camara-reconocimiento.component.html',
  styleUrls: ['./camara-reconocimiento.component.scss'],
  standalone: false
})
export class CamaraReconocimientoComponent implements OnInit, AfterViewInit, OnDestroy {
  @ViewChild('videoElement', { static: false }) videoElement?: ElementRef<HTMLVideoElement>;
  @ViewChild('canvasElement', { static: false }) canvasElement?: ElementRef<HTMLCanvasElement>;

  @Input() senaObjetivo: string = '';
  @Input() modo: 'video' = 'video';
  @Input() tipoContenido?: 'letras' | 'numeros' | 'colores' | 'comunes';
  @Input() nivelDificultad: NivelDificultad = 1;
  @Input() modoContinuo: boolean = false;
  @Input() activarAudio: boolean = true;
  @Input() umbralConfianza: number = 0.60;
  @Output() resultadoEmitido = new EventEmitter<any>();

  private _categoriaId?: number;

  @Input()
  set categoriaId(valor: number | undefined) {
    const anterior = this._categoriaId;
    this._categoriaId = valor;
    if (valor !== undefined && valor !== null && valor !== anterior) {
      this.reconocimientoService?.establecerCategoria(valor);
      if (this.categoriasDisponibles.length > 0) {
        this.categoriaSeleccionada = this.categoriasDisponibles.find(cat => cat.id === valor || cat.dataset_id === valor);
      }
    }
  }

  get categoriaId(): number | undefined {
    return this._categoriaId;
  }

  procesando: boolean = false;
  camaraActiva: boolean = false;
  reconocimientoActivo: boolean = false;
  cargando: boolean = false;
  cargandoDetector: boolean = false;
  error: string = '';
  errorDetalle: string = '';
  pausado: boolean = false;

  mostrarFeedback: boolean = false;
  feedbackTipo: 'exito' | 'error' = 'exito';
  feedbackMensaje: string = '';

  senaDetectada: string = '';
  confianza: number = 0;
  manoDetectada: boolean = false;
  manosDetectadas: number = 0;
  consistenciaTemporal: number = 0;
  framesConsistentes: number = 0;

  intentos: number = 0;
  aciertos: number = 0;
  tiempoInicio: number = 0;
  temporizador: number = 45;
  intervaloTemporizador: any;

  configuracionTiempo: ConfiguracionTiempo;
  tiempoInicial: number = 45;
  umbralDeteccionEstable: number = 2;
  umbralConfianzaMinima: number = 0.60;

  resultadosRecientes: any[] = [];
  deteccionesConsecutivas: number = 0;
  ultimasSenasDetectadas: string[] = [];

  categoriasDisponibles: Categoria[] = [];
  categoriaSeleccionada?: Categoria;
  cargandoCategorias: boolean = false;
  instruccionesAbiertas: boolean = false;

  letraEnVivo: string = '';
  confianzaEnVivo: number = 0;

  fase: Fase = 'posicionando';
  cuenta: number = 3;
  posicionOk: boolean = false;
  posicionDetectada: boolean = false;
  progresoCaptura: number = 0;
  segundosRestantes: number = 0;

  avisoDistancia: string = '';
  esMovil: boolean = false;

  aspectoVideo: string = '4 / 3';
  ratioVideo: number = 4 / 3;
  videoVertical: boolean = false;

  private reconocimientoSubscription?: Subscription;
  estaProcesando: boolean = false;

  private categoriasPromise: Promise<void> = Promise.resolve();

  private ultimoFrameEnviado: number = 0;
  private minIntervaloEntreFrames: number = 55;

  private inicializacionEnProgreso: boolean = false;

  private permisoDenegado: boolean = false;
  private reintentosPermiso: number = 0;
  private maxReintentosPermiso: number = 2;
  private streamActivo: MediaStream | null = null;
  private camaraInicializada: boolean = false;

  private readonly LETRAS_ESTABLES_CONTINUO = 2;
  private readonly LETRAS_ESTABLES_CONTINUO_ESTATICA = 4;
  private readonly MS_SOSTENER_LETRA_ESTATICA = 700;
  private readonly MS_MANO_QUIETA_ESTATICA = 450;
  private readonly UMBRAL_MOVIMIENTO_ESTATICA = 0.010;
  private readonly COOLDOWN_CONTINUO_MS = 500;
  private ultimaLetraEmitidaContinuo: string = '';
  private ultimoTimestampEmisionContinuo: number = 0;
  private bloqueoRepeticionContinuo: boolean = false;

  private readonly LADO_MAX_FRAME = 480;
  private readonly RETRASO_EMIT_EXITO_MS = 1300;

  private readonly MS_POSICION_VERDE = 800;
  private readonly MS_POSICION_ESTABLE = 1600;
  private readonly DURACION_ESTATICA_MS = 2000;
  private readonly DURACION_DINAMICA_MS = 4000;
  private readonly FRAMES_ESTATICA = 12;
  private readonly FRAMES_DINAMICA = 16;
  private readonly MIN_FRAMES_CAPTURA = 3;
  private readonly MIN_FRAMES_UTILES_ESTATICA = 8;
  private readonly MAX_EXTENSIONES_CAPTURA = 2;
  private readonly MAX_FRAMES_SIN_POSICION = 10;
  private readonly MS_SIN_MANO_PARA_AVISO = 2000;

  private posicionOkDesde: number = 0;
  private framesSinPosicion: number = 0;
  private framesCaptura: any[] = [];
  private timerCuenta: any = null;
  private timerCaptura: any = null;
  private timerProgreso: any = null;

  private ultimosSlotsMP: any[] = [[], []];

  private readonly MS_CALENTAMIENTO_DETECTOR = 700;
  private inicioDeteccionMs: number = 0;
  private readonly MS_GRACIA_MANO_PERDIDA = 600;
  private ultimosSlotsValidos: any[] | null = null;
  private ultimoMomentoConMano: number = 0;
  private manoEfectiva: boolean = false;
  private reintentosCaptura: number = 0;

  private slotsPrevios: any[] | null = null;
  private movimientoSuavizado: number = 0;
  private quietaDesde: number = 0;
  private manoQuieta: boolean = false;
  private bufferLimpioPorMovimiento: boolean = false;
  private letraCandidata: string = '';
  private letraCandidataDesde: number = 0;

  private colaVoz: string[] = [];
  private hablandoVoz: boolean = false;
  private emitPendiente: any = null;

  private readonly LETRAS_DINAMICAS_LSP = ['J', 'Ñ', 'Z'];

  constructor(
    private http: HttpClient,
    private autenticacionService: AutenticacionService,
    private reconocimientoService: ReconocimientoService,
    private handDetectionService: HandDetectionService,
    private categoriaService: CategoriaService,
    private cdr: ChangeDetectorRef,
    private ngZone: NgZone,
    private queryClient: QueryClient
  ) {
    this.configuracionTiempo = obtenerConfiguracionTiempo(this.nivelDificultad);
    this.aplicarConfiguracion();
  }

  ngOnInit(): void {
    this.esMovil = this.detectarMovilVertical();
    if (this.esMovil) {
      this.aspectoVideo = '3 / 4';
      this.ratioVideo = 3 / 4;
      this.videoVertical = true;
    }
    this.configuracionTiempo = obtenerConfiguracionTiempo(this.nivelDificultad);
    this.aplicarConfiguracion();
    this.categoriasPromise = this.cargarCategoriasDisponibles();
    this.handDetectionService.precargar().catch(() => { });
    this.reconocimientoService.cargarSenasUnaMano().subscribe({ error: () => { } });
    this.reconocimientoService.precalentarModelos(this._categoriaId).subscribe({ error: () => { } });
  }

  ngAfterViewInit(): void {
    Promise.resolve().then(() => this.inicializarTodo());
  }

  ngOnDestroy(): void {
    if (this.emitPendiente) {
      clearTimeout(this.emitPendiente);
      this.emitPendiente = null;
    }
    this.detenerTodo();
    if (this.reconocimientoSubscription) {
      this.reconocimientoSubscription.unsubscribe();
    }
  }

  private detectarMovilVertical(): boolean {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia('(max-width: 640px) and (orientation: portrait)').matches;
  }

  private canonica(valor: string): string {
    return (valor || '').toString().trim().toUpperCase().replace(/\s+/g, ' ');
  }

  get senaCanonica(): string {
    return this.canonica(this.senaObjetivo);
  }

  private refrescarUI(): void {
    this.ngZone.run(() => this.cdr.detectChanges());
  }

  private async inicializarTodo(): Promise<void> {
    try {
      this.configurarSuscripciones();
      await this.inicializarCamara();
    } catch {
      this.error = 'Error de inicialización';
      this.errorDetalle = 'Intenta recargar la página';
      this.cargando = false;
      this.cdr.detectChanges();
    }
  }

  private configurarCategoriaAutomatica(): void {
    if (this._categoriaId && this._categoriaId > 0) {
      this.categoriaSeleccionada = this.categoriasDisponibles.find(cat => cat.id === this._categoriaId || cat.dataset_id === this._categoriaId);
    } else if (this.tipoContenido) {
      this._categoriaId = this.obtenerCategoriaPorTipo();
    } else if (this.senaObjetivo) {
      this.tipoContenido = this.detectarTipoContenido(this.senaObjetivo);
      this._categoriaId = this.obtenerCategoriaPorTipo();
    } else if (this.categoriasDisponibles.length > 0) {
      this._categoriaId = this.categoriasDisponibles[0].id;
      this.categoriaSeleccionada = this.categoriasDisponibles[0];
    }

    if (this._categoriaId && this._categoriaId > 0) {
      this.reconocimientoService.establecerCategoria(this._categoriaId);
    }
  }

  private esperarCategorias(): Promise<void> {
    return Promise.race([
      this.categoriasPromise,
      new Promise<void>(resolve => setTimeout(resolve, 3000))
    ]);
  }

  private configurarSuscripciones(): void {
    this.reconocimientoSubscription = this.reconocimientoService.resultado$.subscribe(
      (resultado: ResultadoReconocimientoVideo) => {
        this.ngZone.run(() => this.procesarResultadoVideo(resultado));
      }
    );

    this.reconocimientoSubscription.add(
      this.reconocimientoService.estado$.subscribe(activo => {
        this.estaProcesando = activo && this.reconocimientoService.estaProcesando();
      })
    );

    this.reconocimientoSubscription.add(
      this.reconocimientoService.confianza$.subscribe(confianza => {
        this.confianza = confianza;
        this.cdr.detectChanges();
      })
    );
  }

  private cargarCategoriasDisponibles(): Promise<void> {
    this.cargandoCategorias = true;

    return this.queryClient.fetchQuery({
      queryKey: ['categorias-con-modelos'],
      queryFn: () => firstValueFrom(this.categoriaService.listarCategoriasConModelos()),
      staleTime: Infinity
    }).then(response => {
      if (response.exito) {
        this.categoriasDisponibles = response.datos.filter(cat => cat.activa && cat.tiene_modelo);
        if (this._categoriaId) {
          this.categoriaSeleccionada = this.categoriasDisponibles.find(cat => cat.id === this._categoriaId || cat.dataset_id === this._categoriaId);
        }
      }
    }).catch(() => { })
      .finally(() => {
        this.cargandoCategorias = false;
        this.cdr.detectChanges();
      });
  }

  private detectarTipoContenido(sena: string): 'letras' | 'numeros' | 'colores' | 'comunes' {
    const senaUpper = this.canonica(sena);
    if (/^\d+$/.test(senaUpper)) return 'numeros';
    if (/^[A-ZÑ]$/.test(senaUpper)) return 'letras';
    const colores = ['ROJO', 'AZUL', 'VERDE', 'AMARILLO', 'BLANCO', 'NEGRO', 'MORADO', 'NARANJA'];
    if (colores.includes(senaUpper)) return 'colores';
    return 'comunes';
  }

  private esSenaDinamica(sena: string): boolean {
    const s = this.canonica(sena);
    if (!s) return true;
    if (s.length === 1 && /^[A-ZÑ0-9]$/.test(s)) {
      return this.LETRAS_DINAMICAS_LSP.includes(s);
    }
    return true;
  }

  private obtenerCategoriaPorTipo(): number {
    if (this.categoriasDisponibles.length === 0) return 0;

    const mapeoTipos = {
      'letras': ['LETRAS', 'ALFABETO', 'ABECEDARIO'],
      'numeros': ['NUMEROS', 'NÚMEROS', 'DIGITOS', 'DÍGITOS'],
      'colores': ['COLORES'],
      'comunes': ['COMUNES', 'BASICAS', 'BÁSICAS', 'VOCABULARIO', 'EMERGENCIA', 'EMERGENCIAS']
    };

    const nombresBuscados = mapeoTipos[this.tipoContenido!] || ['COMUNES'];

    const categoriaEncontrada = this.categoriasDisponibles.find(cat =>
      nombresBuscados.some(nombre => cat.nombre.toUpperCase().includes(nombre))
    );

    if (categoriaEncontrada) {
      this.categoriaSeleccionada = categoriaEncontrada;
      return categoriaEncontrada.id;
    }

    const categoriaDefault = this.categoriasDisponibles[0];
    if (categoriaDefault) {
      this.categoriaSeleccionada = categoriaDefault;
      return categoriaDefault.id;
    }

    return 0;
  }

  private aplicarConfiguracion(): void {
    this.tiempoInicial = this.configuracionTiempo.tiempo_segundos;
    this.temporizador = this.configuracionTiempo.tiempo_segundos;
    this.umbralDeteccionEstable = Math.max(2, this.configuracionTiempo.detecciones_requeridas - 2);
    const valor = Number(this.umbralConfianza);
    this.umbralConfianzaMinima = Number.isFinite(valor) && valor > 0 && valor <= 1 ? valor : 0.60;
  }

  async inicializarCamara(): Promise<void> {
    if (this.inicializacionEnProgreso || this.camaraInicializada) return;

    if (this.permisoDenegado && this.reintentosPermiso >= this.maxReintentosPermiso) {
      this.mostrarInstruccionesPermiso();
      return;
    }

    this.inicializacionEnProgreso = true;
    this.cargando = true;
    this.error = '';
    this.errorDetalle = '';

    try {
      if (!this.videoElement?.nativeElement || !this.canvasElement?.nativeElement) {
        throw new Error('Elementos de video/canvas no disponibles');
      }

      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Tu navegador no soporta acceso a la cámara');
      }

      this.reconocimientoService.probarConexion().subscribe({ error: () => { } });

      this.cargandoDetector = true;
      const detectorPromise = this.handDetectionService.precargar();
      detectorPromise.catch(() => { });

      const stream = await this.solicitarPermisoCamara();
      this.streamActivo = stream;

      const videoEl = this.videoElement.nativeElement;
      videoEl.srcObject = stream;
      await this.esperarVideoListo(videoEl);
      await videoEl.play();

      this.ajustarCanvasATamanioVideo();
      this.actualizarAspectoVideo();

      this.camaraActiva = true;
      this.camaraInicializada = true;
      this.cargando = false;
      this.reintentosPermiso = 0;
      this.inicializacionEnProgreso = false;
      this.cdr.detectChanges();

      await detectorPromise;
      this.cargandoDetector = false;
      this.cdr.detectChanges();

      await this.iniciarReconocimiento();
    } catch (error: any) {
      this.cargando = false;
      this.cargandoDetector = false;
      this.inicializacionEnProgreso = false;
      this.camaraInicializada = false;
      this.manejarErrorCamara(error);
      this.cdr.detectChanges();
    }
  }

  private esperarVideoListo(video: HTMLVideoElement): Promise<void> {
    if (video.readyState >= 1) return Promise.resolve();
    return new Promise<void>((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error('Timeout cargando video')), 10000);
      video.onloadedmetadata = () => { clearTimeout(timeout); resolve(); };
      video.onerror = () => { clearTimeout(timeout); reject(new Error('Error al cargar el video')); };
    });
  }

  private construirConstraintsCamara(): MediaStreamConstraints {
    if (this.esMovil) {
      // Formato vertical 3:4 con el sensor completo: se ve más torso y más cuerpo.
      // 480x640 es más liviano para el detector que 720x960.
      return {
        video: {
          facingMode: 'user',
          width: { ideal: 480 },
          height: { ideal: 640 },
          aspectRatio: { ideal: 3 / 4 },
          frameRate: { ideal: 24, max: 30 }
        },
        audio: false
      };
    }

    return {
      video: {
        width: { ideal: 640, max: 1280 },
        height: { ideal: 480, max: 720 },
        facingMode: 'user',
        frameRate: { ideal: 24, max: 30 }
      },
      audio: false
    };
  }

  private async solicitarPermisoCamara(): Promise<MediaStream> {
    this.esMovil = this.detectarMovilVertical();

    const stream = await this.obtenerStreamCamara();
    if (!this.esMovil) return stream;

    const corregido = await this.asegurarEncuadreVertical(stream);
    this.ampliarEncuadre(corregido);
    return corregido;
  }

  private async obtenerStreamCamara(): Promise<MediaStream> {
    try {
      return await navigator.mediaDevices.getUserMedia(this.construirConstraintsCamara());
    } catch (error: any) {
      if (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError') {
        this.permisoDenegado = true;
        this.reintentosPermiso++;
        throw error;
      }

      if (error.name === 'OverconstrainedError' || error.name === 'ConstraintNotSatisfiedError') {
        try {
          return await navigator.mediaDevices.getUserMedia({
            video: { facingMode: 'user' },
            audio: false
          });
        } catch (errorFallback: any) {
          if (errorFallback.name === 'NotAllowedError' || errorFallback.name === 'PermissionDeniedError') {
            this.permisoDenegado = true;
            this.reintentosPermiso++;
          }
          throw errorFallback;
        }
      }

      throw error;
    }
  }

  /**
   * Algunos celulares entregan la cámara frontal en horizontal (4:3) aunque
   * la pantalla esté en vertical, y el encuadre queda corto. Si pasa, se pide
   * de nuevo explícitamente en vertical.
   */
  private async asegurarEncuadreVertical(stream: MediaStream): Promise<MediaStream> {
    const ajustes = stream.getVideoTracks()[0]?.getSettings?.();
    if (!ajustes?.width || !ajustes?.height || ajustes.height >= ajustes.width) {
      return stream;
    }

    try {
      const alterno = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: 'user',
          width: { ideal: 480 },
          height: { ideal: 640 }
        },
        audio: false
      });
      const aj = alterno.getVideoTracks()[0]?.getSettings?.();
      if (aj?.width && aj?.height && aj.height > aj.width) {
        stream.getTracks().forEach(t => t.stop());
        return alterno;
      }
      alterno.getTracks().forEach(t => t.stop());
    } catch { }

    return stream;
  }

  /** Si la cámara soporta zoom, se deja en el mínimo (más campo de visión). */
  private ampliarEncuadre(stream: MediaStream): void {
    try {
      const track: any = stream.getVideoTracks()[0];
      const capacidades: any = track?.getCapabilities?.();
      if (capacidades?.zoom && typeof capacidades.zoom.min === 'number') {
        track.applyConstraints({ advanced: [{ zoom: capacidades.zoom.min }] }).catch(() => { });
      }
    } catch { }
  }

  private mostrarInstruccionesPermiso(): void {
    this.error = 'Permiso de cámara denegado';
    this.errorDetalle = 'Debes permitir el acceso a la cámara para continuar.';
  }

  private ajustarCanvasATamanioVideo(): void {
    const video = this.videoElement?.nativeElement;
    const canvas = this.canvasElement?.nativeElement;
    if (video && canvas && video.videoWidth > 0 && video.videoHeight > 0) {
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
    } else if (canvas) {
      canvas.width = 640;
      canvas.height = 480;
    }
  }

  private actualizarAspectoVideo(): void {
    const video = this.videoElement?.nativeElement;
    if (video && video.videoWidth > 0 && video.videoHeight > 0) {
      this.aspectoVideo = `${video.videoWidth} / ${video.videoHeight}`;
      this.ratioVideo = video.videoWidth / video.videoHeight;
      this.videoVertical = video.videoHeight > video.videoWidth;
    }
  }

  onVideoResize(): void {
    this.ajustarCanvasATamanioVideo();
    this.actualizarAspectoVideo();
  }

  private async iniciarDeteccionManos(): Promise<void> {
    if (!this.videoElement?.nativeElement || !this.canvasElement?.nativeElement) return;

    this.inicioDeteccionMs = Date.now();
    await this.handDetectionService.iniciarDeteccion(
      this.videoElement.nativeElement,
      this.canvasElement.nativeElement,
      (results: any) => this.onMediaPipeResults(results)
    );
  }

  private calcularAvisoDistancia(results: any): string {
    const activo = !this.pausado && (this.modoContinuo || this.fase === 'posicionando');
    if (!activo) return '';

    const estado = this.handDetectionService.evaluarEncuadre(results, this.requiereDosManos);

    if (estado === 'ok') return '';

    if (estado === 'sin-mano') {
      if (this.handDetectionService.msSinMano() < this.MS_SIN_MANO_PARA_AVISO) return '';
    }

    return this.handDetectionService.obtenerMensajeEncuadre(estado, this.requiereDosManos);
  }

  private onMediaPipeResults(results: any): void {
    const video = this.videoElement?.nativeElement;
    if (!video || video.readyState < 2) return;

    const nManos = results.multiHandLandmarks ? results.multiHandLandmarks.length : 0;
    const detectada = this.handDetectionService.verificarManoDetectada(results);
    const aviso = this.calcularAvisoDistancia(results);
    const cambio =
      nManos !== this.manosDetectadas ||
      detectada !== this.manoDetectada ||
      aviso !== this.avisoDistancia;

    this.manosDetectadas = nManos;
    this.manoDetectada = detectada;
    this.avisoDistancia = aviso;
    const slotsActuales = this.handDetectionService.obtenerLandmarksConSlotsFijos(results);
    const hayManoAhora = slotsActuales.some((s: any) => Array.isArray(s) && s.length >= 21);
    const ahoraMs = Date.now();

    if (hayManoAhora) {
      this.ultimosSlotsMP = slotsActuales;
      this.ultimosSlotsValidos = slotsActuales;
      this.ultimoMomentoConMano = ahoraMs;
      this.manoEfectiva = detectada;
    } else if (this.ultimosSlotsValidos && ahoraMs - this.ultimoMomentoConMano < this.MS_GRACIA_MANO_PERDIDA) {
      this.ultimosSlotsMP = this.ultimosSlotsValidos;
      this.manoEfectiva = true;
    } else {
      this.ultimosSlotsMP = slotsActuales;
      this.manoEfectiva = false;
    }

    if (ahoraMs - this.inicioDeteccionMs < this.MS_CALENTAMIENTO_DETECTOR) {
      if (cambio) this.refrescarUI();
      return;
    }

    if (this.modoContinuo) {
      this.procesarMediaPipeContinuo();
    } else if (!this.pausado && this.reconocimientoActivo) {
      this.procesarFase(results);
    }

    if (cambio) this.refrescarUI();
  }

  private get exigeManoQuieta(): boolean {
    return !this.esSenaDinamica(this.senaObjetivo);
  }

  private calcularMovimiento(slots: any[]): number {
    const previos = this.slotsPrevios;
    if (!previos) return Number.POSITIVE_INFINITY;

    let suma = 0;
    let n = 0;
    for (let i = 0; i < 2; i++) {
      const a = slots[i];
      const b = previos[i];
      const aOk = Array.isArray(a) && a.length >= 21;
      const bOk = Array.isArray(b) && b.length >= 21;
      if (aOk !== bOk) return Number.POSITIVE_INFINITY;
      if (!aOk) continue;
      for (let k = 0; k < 21; k++) {
        const dx = a[k].x - b[k].x;
        const dy = a[k].y - b[k].y;
        suma += Math.sqrt(dx * dx + dy * dy);
        n++;
      }
    }
    return n > 0 ? suma / n : Number.POSITIVE_INFINITY;
  }

  private actualizarEstabilidadMano(): void {
    const slots = this.ultimosSlotsMP;
    const movimiento = this.calcularMovimiento(slots);
    this.slotsPrevios = slots.map(s => (Array.isArray(s) ? s.map((p: any) => ({ x: p.x, y: p.y })) : []));

    if (!Number.isFinite(movimiento)) {
      this.movimientoSuavizado = this.UMBRAL_MOVIMIENTO_ESTATICA * 3;
    } else {
      this.movimientoSuavizado = this.movimientoSuavizado * 0.6 + movimiento * 0.4;
    }

    if (this.movimientoSuavizado <= this.UMBRAL_MOVIMIENTO_ESTATICA) {
      if (!this.quietaDesde) this.quietaDesde = Date.now();
      this.manoQuieta = Date.now() - this.quietaDesde >= this.MS_MANO_QUIETA_ESTATICA;
    } else {
      this.quietaDesde = 0;
      this.manoQuieta = false;
    }
  }

  private reiniciarEstabilidadMano(): void {
    this.slotsPrevios = null;
    this.movimientoSuavizado = 0;
    this.quietaDesde = 0;
    this.manoQuieta = false;
    this.bufferLimpioPorMovimiento = false;
    this.letraCandidata = '';
    this.letraCandidataDesde = 0;
  }

  private procesarMediaPipeContinuo(): void {
    if (this.manoEfectiva) {
      if (this.ultimosSlotsMP.some(s => Array.isArray(s) && s.length >= 21)) {
        this.actualizarEstabilidadMano();

        if (this.exigeManoQuieta && !this.manoQuieta) {
          if (!this.bufferLimpioPorMovimiento) {
            this.reconocimientoService.limpiarBuffer();
            this.bufferLimpioPorMovimiento = true;
          }
          this.deteccionesConsecutivas = 0;
          this.letraCandidata = '';
          this.letraCandidataDesde = 0;
          return;
        }

        this.bufferLimpioPorMovimiento = false;
        this.capturarYEnviarFrame();
      }
    } else {
      this.bloqueoRepeticionContinuo = false;
      this.reiniciarEstabilidadMano();
      this.reconocimientoService.limpiarBuffer();
    }
  }

  private procesarFase(results: any): void {
    const ok = this.posicionCorrecta(results);

    switch (this.fase) {
      case 'posicionando': {
        let detectada = false;
        let verde = false;

        if (ok) {
          detectada = true;
          if (!this.posicionOkDesde) this.posicionOkDesde = Date.now();
          const transcurrido = Date.now() - this.posicionOkDesde;

          verde = transcurrido >= this.MS_POSICION_VERDE;

          if (transcurrido >= this.MS_POSICION_ESTABLE) {
            this.posicionDetectada = true;
            this.posicionOk = true;
            this.ngZone.run(() => this.iniciarCuenta());
            break;
          }
        } else {
          this.posicionOkDesde = 0;
        }

        if (this.posicionOk !== verde || this.posicionDetectada !== detectada) {
          this.posicionOk = verde;
          this.posicionDetectada = detectada;
          this.refrescarUI();
        }
        break;
      }
      case 'cuenta': {
        break;
      }
      case 'grabando': {
        if (this.ultimosSlotsMP.some(s => Array.isArray(s) && s.length >= 21)) {
          this.framesCaptura.push({
            frame_base64: '',
            timestamp: Date.now(),
            landmarks: this.handDetectionService.convertirSlotsASimplificados(this.ultimosSlotsMP)
          });
        }
        break;
      }
    }
  }

  private posicionCorrecta(results: any): boolean {
    const manos: any[] = results?.multiHandLandmarks ?? [];
    const requeridas = this.requiereDosManos ? 2 : 1;

    if (manos.length < requeridas) return false;
    if (!this.handDetectionService.verificarManoDetectada(results)) return false;

    const dentro = manos.every(m =>
      m.every((p: any) => p.x > 0.03 && p.x < 0.97 && p.y > 0.03 && p.y < 0.97)
    );
    if (!dentro) return false;

    if (requeridas === 2) {
      const xs = manos.map(m => m[0].x).sort((a: number, b: number) => a - b);
      return xs[0] < 0.42 && xs[1] > 0.58;
    }

    return true;
  }

  private reiniciarFases(): void {
    if (this.timerCuenta) {
      clearInterval(this.timerCuenta);
      this.timerCuenta = null;
    }
    if (this.timerCaptura) {
      clearTimeout(this.timerCaptura);
      this.timerCaptura = null;
    }
    this.limpiarTimerProgreso();
    this.fase = 'posicionando';
    this.cuenta = 3;
    this.posicionOk = false;
    this.posicionDetectada = false;
    this.posicionOkDesde = 0;
    this.framesSinPosicion = 0;
    this.framesCaptura = [];
    this.avisoDistancia = '';
    this.handDetectionService.setManosEsperadas(this.requiereDosManos ? 2 : 1);
    this.handDetectionService.setDibujarLandmarks(true);
    this.cdr.detectChanges();
  }

  reanudar(): void {
    if (!this.camaraActiva || !this.camaraInicializada) return;

    if (this.emitPendiente) {
      clearTimeout(this.emitPendiente);
      this.emitPendiente = null;
    }

    this.reconocimientoService.establecerSenaEsperada(this.senaCanonica || null);
    this.pausado = false;
    this.tiempoInicio = Date.now();
    this.reconocimientoActivo = true;
    this.reiniciarFases();
  }

  private iniciarCuenta(): void {
    this.fase = 'cuenta';
    this.cuenta = 3;
    this.framesSinPosicion = 0;
    this.avisoDistancia = '';
    this.handDetectionService.setDibujarLandmarks(false);

    this.timerCuenta = setInterval(() => {
      this.ngZone.run(() => {
        this.cuenta--;
        if (this.cuenta <= 0) {
          clearInterval(this.timerCuenta);
          this.timerCuenta = null;
          this.iniciarCaptura();
        }
        this.cdr.detectChanges();
      });
    }, 1000);

    this.cdr.detectChanges();
  }

  private iniciarCaptura(conservar: boolean = false): void {
    const duracion = this.duracionCapturaMs;

    this.fase = 'grabando';
    if (!conservar) this.framesCaptura = [];
    this.progresoCaptura = 0;
    this.segundosRestantes = Math.ceil(duracion / 1000);

    const inicio = Date.now();
    this.limpiarTimerProgreso();
    this.timerProgreso = setInterval(() => {
      this.ngZone.run(() => {
        const transcurrido = Date.now() - inicio;
        this.progresoCaptura = Math.min(100, (transcurrido / duracion) * 100);
        this.segundosRestantes = Math.max(0, Math.ceil((duracion - transcurrido) / 1000));
        this.cdr.detectChanges();
      });
    }, 100);

    this.timerCaptura = setTimeout(() => {
      this.timerCaptura = null;
      this.finalizarCaptura();
    }, duracion);
  }

  private limpiarTimerProgreso(): void {
    if (this.timerProgreso) {
      clearInterval(this.timerProgreso);
      this.timerProgreso = null;
    }
  }

  private muestrear(frames: any[], n: number): any[] {
    if (frames.length <= n) return [...frames];
    const paso = (frames.length - 1) / (n - 1);
    return Array.from({ length: n }, (_, i) => frames[Math.round(i * paso)]);
  }

  private finalizarCaptura(): void {
    this.limpiarTimerProgreso();
    this.ngZone.run(() => {
      const minimoUtil = this.esSenaDinamica(this.senaObjetivo) ? this.MIN_FRAMES_CAPTURA : this.MIN_FRAMES_UTILES_ESTATICA;
      if (this.framesCaptura.length < minimoUtil && this.reintentosCaptura < this.MAX_EXTENSIONES_CAPTURA) {
        this.reintentosCaptura++;
        this.iniciarCaptura(true);
        return;
      }

      if (this.framesCaptura.length < this.MIN_FRAMES_CAPTURA) {
        this.reintentosCaptura = 0;
        this.mostrarFeedbackTemporal('error', 'No se detectaron tus manos. Intenta de nuevo.');
        this.reiniciarFases();
        return;
      }
      this.reintentosCaptura = 0;

      this.fase = 'procesando';
      this.cdr.detectChanges();

      const base = this.esSenaDinamica(this.senaObjetivo)
        ? this.framesCaptura
        : this.framesCaptura.slice(-Math.max(this.framesAEnviar * 2, this.framesAEnviar));
      const frames = this.muestrear(base, this.framesAEnviar);

      this.reconocimientoService
        .procesarSecuenciaFrames(frames, this._categoriaId)
        .subscribe({
          next: (resp) => this.ngZone.run(() => this.manejarRespuestaCaptura(resp)),
          error: () => this.ngZone.run(() => {
            this.mostrarFeedbackTemporal('error', 'No se pudo procesar. Intenta de nuevo.');
            this.reiniciarFases();
          })
        });
    });
  }

  private manejarRespuestaCaptura(resp: any): void {
    if (!this.reconocimientoActivo) return;

    const datos = resp?.datos;

    if (!resp?.exito || !datos) {
      this.mostrarFeedbackTemporal('error', 'No se pudo reconocer la seña. Intenta de nuevo.');
      this.reiniciarFases();
      return;
    }

    let conf = Number(datos.confianza ?? 0);
    if (!isFinite(conf)) conf = 0;
    if (conf > 1) conf = conf / 100;

    const senaDetectadaTexto = (datos.sena_detectada || '').toString().trim().toUpperCase();
    const sena = this.canonica(senaDetectadaTexto);
    const objetivo = this.senaCanonica;
    const acierto = sena !== '' && sena === objetivo && conf >= this.umbralConfianzaMinima;

    this.intentos++;
    if (acierto) this.aciertos++;

    const resultado = {
      exito: acierto,
      precision: conf,
      sena_reconocida: sena,
      tiempo: Math.floor((Date.now() - this.tiempoInicio) / 1000),
      intentos: this.intentos,
      mensaje: acierto ? 'Reconocimiento exitoso' : 'No se reconoció la seña',
      modo: 'video',
      categoria_id: this._categoriaId,
      tipo_contenido: this.tipoContenido,
      categoria_nombre: this.categoriaSeleccionada?.nombre
    };

    this.reconocimientoActivo = false;
    this.fase = 'espera';
    this.handDetectionService.setDibujarLandmarks(false);

    if (acierto) {
      if (this.activarAudio) {
        this.reproducirLetraPorVoz(sena);
      }
      this.mostrarFeedbackTemporal('exito', `¡Correcto! Seña ${sena} detectada`);
    }

    const retraso = acierto && this.activarAudio ? this.RETRASO_EMIT_EXITO_MS : 0;

    this.emitPendiente = setTimeout(() => {
      this.emitPendiente = null;
      this.resultadoEmitido.emit(resultado);
    }, retraso);
  }

  private capturarYEnviarFrame(): void {
    if (!this.reconocimientoActivo || this.pausado) return;

    const ahora = Date.now();
    if (ahora - this.ultimoFrameEnviado < this.minIntervaloEntreFrames) return;

    const landmarksSimplificados = this.handDetectionService.convertirSlotsASimplificados(this.ultimosSlotsMP);

    let frameBase64 = '';
    if (!landmarksSimplificados || landmarksSimplificados.length === 0) {
      const capturado = this.capturarFrameDesdeVideo();
      if (!capturado) return;
      frameBase64 = capturado;
    }

    this.reconocimientoService.agregarFrame(frameBase64, landmarksSimplificados);
    this.ultimoFrameEnviado = ahora;
  }

  private capturarFrameDesdeVideo(): string | null {
    const video = this.videoElement?.nativeElement;
    if (!video) return null;

    try {
      const anchoVideo = video.videoWidth || 640;
      const altoVideo = video.videoHeight || 480;
      const escala = Math.min(1, this.LADO_MAX_FRAME / Math.max(anchoVideo, altoVideo));
      const anchoDestino = Math.max(1, Math.round(anchoVideo * escala));
      const altoDestino = Math.max(1, Math.round(altoVideo * escala));

      const tempCanvas = document.createElement('canvas');
      tempCanvas.width = anchoDestino;
      tempCanvas.height = altoDestino;
      const tempCtx = tempCanvas.getContext('2d');
      if (!tempCtx) return null;

      tempCtx.drawImage(video, 0, 0, anchoDestino, altoDestino);
      return tempCanvas.toDataURL('image/jpeg', 0.85);
    } catch (error) {
      return null;
    }
  }

  async iniciarReconocimiento(): Promise<void> {
    try {
      if (!this.videoElement?.nativeElement) throw new Error('Elemento de video no disponible');
      if (!this.camaraActiva || !this.camaraInicializada) throw new Error('Cámara no activa');

      await this.esperarCategorias();
      this.configurarCategoriaAutomatica();

      this.reconocimientoService.establecerSenaEsperada(this.senaCanonica || null);

      this.estaProcesando = false;
      this.pausado = false;
      this.tiempoInicio = Date.now();
      this.intentos = 0;
      this.aciertos = 0;
      this.resultadosRecientes = [];
      this.deteccionesConsecutivas = 0;
      this.manosDetectadas = 0;
      this.ultimasSenasDetectadas = [];
      this.ultimoFrameEnviado = 0;
      this.confianza = 0;
      this.avisoDistancia = '';
      this.ultimaLetraEmitidaContinuo = '';
      this.ultimoTimestampEmisionContinuo = 0;
      this.bloqueoRepeticionContinuo = false;
      this.reiniciarEstabilidadMano();

      if (this.modoContinuo) {
        const tipoInicial = this.esSenaDinamica(this.senaObjetivo) ? 'DINAMICA' : 'ESTATICA';
        this.reconocimientoService.establecerTipoSenaInicial(tipoInicial);
        this.reconocimientoService.iniciarReconocimiento();
        this.reconocimientoActivo = true;
        this.fase = 'continuo';
        this.handDetectionService.setDibujarLandmarks(true);
        this.iniciarTemporizador();
      } else {
        this.reconocimientoActivo = true;
        this.reiniciarFases();
      }

      this.handDetectionService.setManosEsperadas(this.requiereDosManos ? 2 : 1);
      await this.iniciarDeteccionManos();
    } catch (error: any) {
      this.error = 'Error al iniciar reconocimiento';
      this.errorDetalle = error.message;
      this.reconocimientoActivo = false;
      this.cdr.detectChanges();
    }
  }

  private procesarResultadoVideo(resultado: ResultadoReconocimientoVideo): void {
    if (!this.modoContinuo) return;
    if (!this.reconocimientoActivo || this.pausado) return;

    this.senaDetectada = this.canonica(resultado.sena_detectada || '');
    this.confianza = resultado.confianza || 0;
    this.letraEnVivo = this.senaDetectada;
    this.confianzaEnVivo = this.confianza;

    this.verificarDeteccionContinua();

    this.cdr.detectChanges();
  }

  private verificarDeteccionContinua(): void {
    const letra = this.senaDetectada.trim().toUpperCase();
    const estatica = this.exigeManoQuieta;

    if (!letra || letra === 'DESCONOCIDO' || letra === '?') {
      this.deteccionesConsecutivas = 0;
      this.bloqueoRepeticionContinuo = false;
      this.letraCandidata = '';
      this.letraCandidataDesde = 0;
      return;
    }
    if (this.confianza < this.umbralConfianzaMinima) {
      this.deteccionesConsecutivas = 0;
      this.letraCandidata = '';
      this.letraCandidataDesde = 0;
      return;
    }
    if (estatica && !this.manoQuieta) {
      this.deteccionesConsecutivas = 0;
      this.letraCandidata = '';
      this.letraCandidataDesde = 0;
      return;
    }

    if (letra !== this.letraCandidata) {
      this.letraCandidata = letra;
      this.letraCandidataDesde = Date.now();
    }

    if (letra !== this.ultimaLetraEmitidaContinuo) {
      this.bloqueoRepeticionContinuo = false;
    }

    if (letra === this.ultimasSenasDetectadas[this.ultimasSenasDetectadas.length - 1]) {
      this.deteccionesConsecutivas++;
    } else {
      this.deteccionesConsecutivas = 1;
    }

    this.ultimasSenasDetectadas.push(letra);
    if (this.ultimasSenasDetectadas.length > 5) this.ultimasSenasDetectadas.shift();

    const requeridas = estatica ? this.LETRAS_ESTABLES_CONTINUO_ESTATICA : this.LETRAS_ESTABLES_CONTINUO;
    if (this.deteccionesConsecutivas < requeridas) return;
    if (estatica && Date.now() - this.letraCandidataDesde < this.MS_SOSTENER_LETRA_ESTATICA) return;

    if (letra === this.ultimaLetraEmitidaContinuo && this.bloqueoRepeticionContinuo) return;

    const ahora = Date.now();
    if (ahora - this.ultimoTimestampEmisionContinuo < this.COOLDOWN_CONTINUO_MS) return;

    this.ultimaLetraEmitidaContinuo = letra;
    this.ultimoTimestampEmisionContinuo = ahora;
    this.bloqueoRepeticionContinuo = true;
    this.deteccionesConsecutivas = 0;

    if (this.activarAudio) {
      this.reproducirLetraPorVoz(letra);
    }

    this.resultadoEmitido.emit({
      exito: true,
      precision: this.confianza,
      sena_reconocida: letra,
      tiempo: Math.floor((Date.now() - this.tiempoInicio) / 1000),
      intentos: this.intentos,
      mensaje: 'Letra detectada',
      modo: 'continuo',
      categoria_id: this._categoriaId,
      tipo_contenido: this.tipoContenido,
      categoria_nombre: this.categoriaSeleccionada?.nombre
    });

    this.mostrarFeedbackTemporal('exito', `Letra detectada: ${letra}`);
  }

  private reproducirLetraPorVoz(texto: string): void {
    if (!window.speechSynthesis) return;

    if (this.colaVoz.length >= 5) {
      this.colaVoz.shift();
    }
    this.colaVoz.push(texto);
    this.procesarColaVoz();
  }

  private procesarColaVoz(): void {
    if (this.hablandoVoz || this.colaVoz.length === 0 || !window.speechSynthesis) {
      return;
    }

    const texto = this.colaVoz.shift()!;
    this.hablandoVoz = true;

    const utterance = new SpeechSynthesisUtterance(texto);
    utterance.lang = 'es-PE';
    utterance.rate = 1.0;
    utterance.pitch = 1.0;
    utterance.volume = 1.0;

    utterance.onend = () => {
      this.hablandoVoz = false;
      this.procesarColaVoz();
    };

    utterance.onerror = () => {
      this.hablandoVoz = false;
      this.procesarColaVoz();
    };

    window.speechSynthesis.speak(utterance);
  }

  private detenerColaVoz(): void {
    this.colaVoz = [];
    this.hablandoVoz = false;
    if (window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
  }

  private manejarTiempoAgotado(): void {
    this.intentos++;
    this.reconocimientoActivo = false;
    this.detenerTemporizador();
    this.reconocimientoService.detenerReconocimiento();

    this.mostrarFeedbackTemporal('error', 'Tiempo agotado. Intenta de nuevo.');

    setTimeout(() => {
      this.resultadoEmitido.emit({
        exito: false,
        precision: this.confianza,
        sena_reconocida: this.senaDetectada,
        tiempo: this.tiempoInicial,
        intentos: this.intentos,
        mensaje: 'Tiempo agotado',
        modo: 'video',
        manosDetectadas: this.manosDetectadas,
        categoria_id: this._categoriaId,
        tipo_contenido: this.tipoContenido,
        categoria_nombre: this.categoriaSeleccionada?.nombre
      });
    }, 2000);
  }

  private mostrarFeedbackTemporal(tipo: 'exito' | 'error', mensaje: string): void {
    this.feedbackTipo = tipo;
    this.feedbackMensaje = mensaje;
    this.mostrarFeedback = true;
    setTimeout(() => {
      this.mostrarFeedback = false;
      this.cdr.detectChanges();
    }, 2500);
  }

  private iniciarTemporizador(): void {
    this.detenerTemporizador();
    this.temporizador = this.tiempoInicial;

    this.intervaloTemporizador = setInterval(() => {
      this.temporizador--;
      if (this.temporizador === 10) {
        this.mostrarFeedbackTemporal('error', 'Quedan 10 segundos!');
      }
      this.ngZone.run(() => this.cdr.markForCheck());
      if (this.temporizador <= 0) {
        this.manejarTiempoAgotado();
      }
    }, 1000);
  }

  private detenerTemporizador(): void {
    if (this.intervaloTemporizador) {
      clearInterval(this.intervaloTemporizador);
      this.intervaloTemporizador = null;
    }
  }

  reiniciarIntento(): void {
    if (!this.modoContinuo) {
      if (this.fase === 'procesando') return;
      this.reiniciarFases();
      return;
    }

    this.detenerTemporizador();
    this.reconocimientoService.detenerReconocimiento();
    this.resetearEstadoSinDetener();

    setTimeout(() => {
      if (this.camaraActiva && this.camaraInicializada) {
        this.reconocimientoService.iniciarReconocimiento();
        this.reconocimientoActivo = true;
        this.tiempoInicio = Date.now();
        this.iniciarTemporizador();
      }
    }, 500);
  }

  togglePausa(): void {
    this.pausado = !this.pausado;
    if (this.pausado) {
      this.avisoDistancia = '';
      this.detenerTemporizador();
      this.reconocimientoService.detenerReconocimiento();
    } else {
      this.reconocimientoService.iniciarReconocimiento();
      this.iniciarTemporizador();
    }
  }

  detenerCamara(): void {
    this.detenerTodo();
  }

  reiniciarReconocimiento(): void {
    this.detenerTemporizador();
    this.reconocimientoService.detenerReconocimiento();

    this.reconocimientoActivo = false;
    this.estaProcesando = false;
    this.resultadosRecientes = [];
    this.deteccionesConsecutivas = 0;
    this.senaDetectada = '';
    this.confianza = 0;
    this.manosDetectadas = 0;
    this.ultimasSenasDetectadas = [];
    this.ultimoFrameEnviado = 0;
    this.intentos = 0;
    this.aciertos = 0;
    this.pausado = false;
    this.avisoDistancia = '';
    this.ultimaLetraEmitidaContinuo = '';
    this.ultimoTimestampEmisionContinuo = 0;
    this.bloqueoRepeticionContinuo = false;

    setTimeout(() => {
      if (this.camaraActiva && this.camaraInicializada && !this.cargando) {
        this.iniciarReconocimiento();
      }
    }, 500);
  }

  detenerReconocimiento(): void {
    this.detenerTemporizador();
    this.reconocimientoService.detenerReconocimiento();
    this.reconocimientoActivo = false;
    this.estaProcesando = false;
    this.pausado = true;
    this.avisoDistancia = '';
  }

  resetearEstadoSinDetener(): void {
    this.deteccionesConsecutivas = 0;
    this.ultimasSenasDetectadas = [];
    this.senaDetectada = '';
    this.confianza = 0;
    this.avisoDistancia = '';
    this.reconocimientoService.limpiarBuffer();
  }

  detenerTodo(): void {
    this.detenerTemporizador();

    if (this.timerCuenta) {
      clearInterval(this.timerCuenta);
      this.timerCuenta = null;
    }
    if (this.timerCaptura) {
      clearTimeout(this.timerCaptura);
      this.timerCaptura = null;
    }
    this.limpiarTimerProgreso();

    this.reconocimientoService.detenerReconocimiento();
    this.handDetectionService.detenerDeteccion();
    this.handDetectionService.setDibujarLandmarks(true);
    this.detenerColaVoz();

    if (this.streamActivo) {
      try {
        this.streamActivo.getTracks().forEach(track => track.stop());
        this.streamActivo = null;
      } catch (error) { }
    }

    if (this.videoElement?.nativeElement?.srcObject) {
      try {
        const stream = this.videoElement.nativeElement.srcObject as MediaStream;
        stream.getTracks().forEach(track => track.stop());
        this.videoElement.nativeElement.srcObject = null;
      } catch (error) { }
    }

    this.reconocimientoActivo = false;
    this.camaraActiva = false;
    this.camaraInicializada = false;
    this.cargandoDetector = false;
    this.pausado = false;
    this.estaProcesando = false;
    this.manosDetectadas = 0;
    this.ultimasSenasDetectadas = [];
    this.ultimoFrameEnviado = 0;
    this.inicializacionEnProgreso = false;
    this.ultimosSlotsMP = [[], []];
    this.ultimosSlotsValidos = null;
    this.ultimoMomentoConMano = 0;
    this.manoEfectiva = false;
    this.reintentosCaptura = 0;
    this.reiniciarEstabilidadMano();
    this.bloqueoRepeticionContinuo = false;
    this.framesCaptura = [];
    this.posicionOk = false;
    this.posicionDetectada = false;
    this.posicionOkDesde = 0;
    this.framesSinPosicion = 0;
    this.avisoDistancia = '';
  }

  cancelarPractica(): void {
    if (this.emitPendiente) {
      clearTimeout(this.emitPendiente);
      this.emitPendiente = null;
    }
    this.resultadoEmitido.emit({
      exito: false,
      precision: 0,
      sena_reconocida: '',
      tiempo: 0,
      intentos: this.intentos,
      mensaje: 'Cancelado',
      modo: 'video',
      manosDetectadas: this.manosDetectadas,
      consistencia: 0,
      categoria_id: this._categoriaId,
      tipo_contenido: this.tipoContenido,
      categoria_nombre: this.categoriaSeleccionada?.nombre
    });
    this.detenerTodo();
  }

  private manejarErrorCamara(error: any): void {
    const errorName = error.name || '';
    const errorMessage = error.message || '';

    if (errorName === 'NotAllowedError' || errorName === 'PermissionDeniedError') {
      this.error = 'Permiso de cámara denegado';
      this.errorDetalle = 'Haz clic en "Reintentar" y permite el acceso cuando el navegador lo solicite.';
      this.permisoDenegado = true;
    } else if (errorName === 'NotFoundError') {
      this.error = 'No se encontró cámara';
      this.errorDetalle = 'Verifica que tu dispositivo tenga una cámara conectada.';
    } else if (errorName === 'NotReadableError') {
      this.error = 'Cámara en uso';
      this.errorDetalle = 'Cierra otras aplicaciones que usen la cámara.';
    } else if (errorMessage.includes('servidor')) {
      this.error = 'Error de conexión';
      this.errorDetalle = 'No se pudo conectar con el servidor.';
    } else if (errorMessage.includes('Timeout')) {
      this.error = 'Tiempo de espera agotado';
      this.errorDetalle = 'La cámara tardó demasiado en responder. Reintenta.';
    } else {
      this.error = 'Error de cámara';
      this.errorDetalle = errorMessage || 'Recarga la página e intenta de nuevo.';
    }
  }

  get colorConfianza(): string {
    if (this.confianza >= 0.8) return '#4caf50';
    if (this.confianza >= 0.6) return '#ff9800';
    return '#f44336';
  }

  get porcentajeConfianza(): number {
    return Math.round(this.confianza * 100);
  }

  get estadoMano(): string {
    if (this.manosDetectadas === 0) return 'No detectada';
    if (this.manosDetectadas === 1) return '1 mano';
    return `${this.manosDetectadas} manos`;
  }

  get infoConfiguracion(): string {
    return this.configuracionTiempo.descripcion;
  }

  get requiereDosManos(): boolean {
    const s = this.senaCanonica;
    if (this.reconocimientoService.esSenaUnaMano(s)) return false;
    return s.length > 1;
  }

  get textoGuia(): string {
    if (this.posicionOk) return '¡Perfecto! No te muevas';
    if (this.posicionDetectada) return 'Casi listo, mantén la posición...';
    if (this.avisoDistancia) return this.avisoDistancia;

    if (this.esMovil) {
      return this.requiereDosManos
        ? 'Aleja el celular hasta ver tu torso y ambas manos abiertas a los lados'
        : 'Aleja el celular hasta ver tu torso y tu mano completa';
    }

    return this.requiereDosManos
      ? 'Ubica tu rostro en el óvalo y tus manos abiertas a los lados'
      : 'Ubica tu rostro en el óvalo y tu mano dentro del encuadre';
  }

  get progresoDeteccion(): number {
    return Math.min((this.deteccionesConsecutivas / this.umbralDeteccionEstable) * 100, 100);
  }

  get estadoSistema(): string {
    if (!this.camaraActiva) return 'Cámara inactiva';
    if (!this.reconocimientoActivo) return 'Reconocimiento pausado';
    if (this.estaProcesando) return 'Procesando...';
    return 'Activo';
  }

  get puedeIniciar(): boolean {
    return this.camaraActiva && !this.cargando && !this.inicializacionEnProgreso;
  }

  get infoCategoria(): string {
    if (!this.categoriaSeleccionada) return 'Sin categoría';
    return this.categoriaSeleccionada.nombre;
  }

  get infoModelo(): string {
    return 'Modelo global';
  }

  get duracionCapturaMs(): number {
    return this.esSenaDinamica(this.senaObjetivo) ? this.DURACION_DINAMICA_MS : this.DURACION_ESTATICA_MS;
  }

  get duracionCapturaSeg(): number {
    return this.duracionCapturaMs / 1000;
  }

  get framesAEnviar(): number {
    return this.esSenaDinamica(this.senaObjetivo) ? this.FRAMES_DINAMICA : this.FRAMES_ESTATICA;
  }

  get precisionModelo(): number {
    const valor = Number(this.categoriaSeleccionada?.modelo_accuracy ?? 0);
    if (!isFinite(valor)) return 0;
    return valor <= 1 ? valor * 100 : valor;
  }

  toggleInstrucciones(): void {
    this.instruccionesAbiertas = !this.instruccionesAbiertas;
  }
}