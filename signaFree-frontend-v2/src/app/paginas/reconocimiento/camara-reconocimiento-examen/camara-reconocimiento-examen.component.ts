import { Component, OnInit, OnDestroy, AfterViewInit, ViewChild, ElementRef, Input, Output, EventEmitter, ChangeDetectorRef, NgZone } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { AutenticacionService } from '../../../servicios/autenticacion.service';
import { ReconocimientoService, ResultadoReconocimientoVideo } from '../../../servicios/reconocimiento.service';
import { CategoriaService, Categoria } from '../../../servicios/categoria.service';
import { HandDetectionService } from '../../../servicios/hand-detection.service';
import { Subscription, firstValueFrom } from 'rxjs';
import { obtenerConfiguracionTiempo, ConfiguracionTiempo, NivelDificultad } from '../../../config/tiempos-practica.config';

@Component({
  selector: 'app-camara-reconocimiento-examen',
  templateUrl: './camara-reconocimiento-examen.component.html',
  styleUrls: ['./camara-reconocimiento-examen.component.scss'],
  standalone: false
})
export class CamaraReconocimientoExamenComponent implements OnInit, AfterViewInit, OnDestroy {
  @ViewChild('videoElement', { static: false }) videoElement?: ElementRef<HTMLVideoElement>;
  @ViewChild('canvasElement', { static: false }) canvasElement?: ElementRef<HTMLCanvasElement>;

  @Input() senaObjetivo: string = '';
  @Input() categoriaId?: number;
  @Input() tipoContenido?: 'letras' | 'numeros' | 'colores' | 'comunes';
  @Input() nivelDificultad: NivelDificultad = 1;
  @Input() activarAudio: boolean = true;
  @Output() resultadoEmitido = new EventEmitter<any>();

  procesando: boolean = false;
  camaraActiva: boolean = false;
  reconocimientoActivo: boolean = false;
  cargando: boolean = false;
  cargandoDetector: boolean = false;
  error: string = '';
  errorDetalle: string = '';

  senaDetectada: string = '';
  confianza: number = 0;
  manoDetectada: boolean = false;
  manosDetectadas: number = 0;

  temporizador: number = 45;
  intervaloTemporizador: any;

  configuracionTiempo: ConfiguracionTiempo;
  tiempoInicial: number = 45;
  umbralDeteccionEstable: number = 3;
  umbralConfianzaMinima: number = 0.75;
  deteccionesConsecutivas: number = 0;

  private categoriasDisponibles: Categoria[] = [];
  private categoriaSeleccionada?: Categoria;
  private categoriasPromise: Promise<void> = Promise.resolve();

  private reconocimientoSubscription?: Subscription;
  estaProcesando: boolean = false;

  private ultimoFrameEnviado: number = 0;
  private minIntervaloEntreFrames: number = 55;
  private ultimosSlotsMP: any[] = [[], []];

  private inicializacionEnProgreso: boolean = false;

  private permisoDenegado: boolean = false;
  private reintentosPermiso: number = 0;
  private maxReintentosPermiso: number = 2;

  private streamActivo: MediaStream | null = null;
  private camaraInicializada: boolean = false;
  private componenteDestruido: boolean = false;

  private readonly RETRASO_EMIT_EXITO_MS = 1300;
  private colaVoz: string[] = [];
  private hablandoVoz: boolean = false;
  private emitPendiente: any = null;

  constructor(
    private http: HttpClient,
    private autenticacionService: AutenticacionService,
    private reconocimientoService: ReconocimientoService,
    private handDetectionService: HandDetectionService,
    private categoriaService: CategoriaService,
    private cdr: ChangeDetectorRef,
    private ngZone: NgZone
  ) {
    this.configuracionTiempo = obtenerConfiguracionTiempo(this.nivelDificultad);
    this.aplicarConfiguracion();
  }

  ngOnInit(): void {
    this.componenteDestruido = false;

    this.configuracionTiempo = obtenerConfiguracionTiempo(this.nivelDificultad);
    this.aplicarConfiguracion();

    this.categoriasPromise = this.cargarCategoriasDisponibles();

    if (this.categoriaId) {
      this.reconocimientoService.establecerCategoria(this.categoriaId);
    }

    if (!this.tipoContenido && this.senaObjetivo) {
      this.tipoContenido = this.detectarTipoContenido(this.senaObjetivo);
    }

    this.reconocimientoSubscription = this.reconocimientoService.resultado$.subscribe(
      (resultado: ResultadoReconocimientoVideo) => {
        if (!this.componenteDestruido) {
          this.ngZone.run(() => {
            this.procesarResultadoVideo(resultado);
          });
        }
      }
    );

    this.reconocimientoSubscription.add(
      this.reconocimientoService.estado$.subscribe(activo => {
        if (!this.componenteDestruido) {
          this.estaProcesando = activo && this.reconocimientoService.estaProcesando();
        }
      })
    );

    this.reconocimientoSubscription.add(
      this.reconocimientoService.confianza$.subscribe(confianza => {
        if (!this.componenteDestruido) {
          this.confianza = confianza;
          this.cdr.detectChanges();
        }
      })
    );
  }

  ngAfterViewInit(): void {
    Promise.resolve().then(() => {
      if (!this.componenteDestruido && !this.inicializacionEnProgreso && !this.camaraActiva) {
        this.inicializarCamara();
      }
    });
  }

  ngOnDestroy(): void {
    this.componenteDestruido = true;
    this.detenerTodoInmediatamente();
  }

  private refrescarUI(): void {
    if (this.componenteDestruido) return;
    this.ngZone.run(() => this.cdr.detectChanges());
  }

  private aplicarConfiguracion(): void {
    this.tiempoInicial = this.configuracionTiempo.tiempo_segundos;
    this.temporizador = this.configuracionTiempo.tiempo_segundos;
    this.umbralDeteccionEstable = Math.max(3, this.configuracionTiempo.detecciones_requeridas);
    this.umbralConfianzaMinima = Math.max(0.70, this.configuracionTiempo.umbral_confianza);
  }

  private cargarCategoriasDisponibles(): Promise<void> {
    return firstValueFrom(this.categoriaService.listarCategoriasConModelos())
      .then((response: any) => {
        if (response?.exito) {
          this.categoriasDisponibles = response.datos.filter((cat: Categoria) =>
            cat.activa && cat.tiene_modelo && cat.modelo_activo
          );

          if (this.categoriaId) {
            this.categoriaSeleccionada = this.categoriasDisponibles.find(
              cat => cat.id === this.categoriaId
            );
          }
        }
      })
      .catch(() => { });
  }

  private esperarCategorias(): Promise<void> {
    return Promise.race([
      this.categoriasPromise,
      new Promise<void>(resolve => setTimeout(resolve, 3000))
    ]);
  }

  private detectarTipoContenido(sena: string): 'letras' | 'numeros' | 'colores' | 'comunes' {
    const senaUpper = sena.toUpperCase().trim();

    if (/^\d+$/.test(senaUpper)) {
      return 'numeros';
    }

    if (/^[A-ZÑ]$/.test(senaUpper)) {
      return 'letras';
    }

    const colores = ['ROJO', 'AZUL', 'VERDE', 'AMARILLO', 'BLANCO', 'NEGRO', 'MORADO', 'NARANJA'];
    if (colores.includes(senaUpper)) {
      return 'colores';
    }

    return 'comunes';
  }

  private determinarCategoriaPorTipo(): number {
    if (this.categoriasDisponibles.length === 0) {
      return 0;
    }

    const mapeoTipos = {
      'letras': ['Letras', 'Alfabeto', 'Abecedario', 'LETRAS', 'ALFABETO'],
      'numeros': ['Números', 'Números LSM', 'Dígitos', 'NUMEROS', 'DIGITOS', 'NÚMEROS'],
      'colores': ['Colores', 'Colores Básicos', 'COLORES'],
      'comunes': ['Comunes', 'Básicas', 'Señas Comunes', 'Vocabulario', 'COMUNES']
    };

    const nombresBuscados = mapeoTipos[this.tipoContenido!] || ['Comunes'];

    const categoriaEncontrada = this.categoriasDisponibles.find(cat =>
      nombresBuscados.some(nombre =>
        cat.nombre.toUpperCase().includes(nombre.toUpperCase())
      )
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

  private detenerTodoInmediatamente(): void {
    this.componenteDestruido = true;
    this.reconocimientoActivo = false;
    this.camaraActiva = false;
    this.camaraInicializada = false;
    this.cargandoDetector = false;
    this.estaProcesando = false;

    this.detenerTemporizador();

    if (this.emitPendiente) {
      clearTimeout(this.emitPendiente);
      this.emitPendiente = null;
    }

    this.detenerColaVoz();

    try {
      this.reconocimientoService.detenerReconocimiento();
    } catch (error) { }

    this.handDetectionService.detenerDeteccion().catch(() => { });
    this.handDetectionService.setDibujarLandmarks(true);

    this.detenerMediaStream();

    if (this.videoElement?.nativeElement) {
      try {
        const videoEl = this.videoElement.nativeElement;
        videoEl.pause();
        videoEl.srcObject = null;
        videoEl.load();
      } catch (error) { }
    }

    if (this.canvasElement?.nativeElement) {
      try {
        const canvas = this.canvasElement.nativeElement;
        const ctx = canvas.getContext('2d');
        if (ctx) {
          ctx.clearRect(0, 0, canvas.width, canvas.height);
        }
      } catch (error) { }
    }

    if (this.reconocimientoSubscription) {
      this.reconocimientoSubscription.unsubscribe();
      this.reconocimientoSubscription = undefined;
    }

    this.resetearEstado();
    this.ultimosSlotsMP = [[], []];
    this.inicializacionEnProgreso = false;
  }

  private detenerMediaStream(): void {
    if (this.streamActivo) {
      this.streamActivo.getTracks().forEach(track => {
        track.stop();
      });
      this.streamActivo = null;
    }

    if (this.videoElement?.nativeElement?.srcObject) {
      const stream = this.videoElement.nativeElement.srcObject as MediaStream;
      stream.getTracks().forEach(track => track.stop());
    }
  }

  async inicializarCamara(): Promise<void> {
    if (this.componenteDestruido) {
      return;
    }

    if (this.inicializacionEnProgreso) {
      return;
    }

    if (this.camaraActiva && this.streamActivo) {
      return;
    }

    if (this.permisoDenegado && this.reintentosPermiso >= this.maxReintentosPermiso) {
      this.mostrarInstruccionesPermiso();
      return;
    }

    this.inicializacionEnProgreso = true;
    this.camaraInicializada = false;

    try {
      this.cargando = true;
      this.error = '';
      this.errorDetalle = '';

      if (!this.videoElement?.nativeElement) {
        throw new Error('Elemento de video no disponible');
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

      if (this.componenteDestruido) {
        this.detenerMediaStream();
        return;
      }

      const videoEl = this.videoElement.nativeElement;
      videoEl.srcObject = stream;

      await this.esperarVideoListo(videoEl);

      if (this.componenteDestruido) {
        this.detenerMediaStream();
        return;
      }

      await videoEl.play();

      this.ajustarCanvasATamanioVideo();

      this.camaraActiva = true;
      this.camaraInicializada = true;
      this.cargando = false;
      this.reintentosPermiso = 0;
      this.inicializacionEnProgreso = false;

      this.cdr.detectChanges();

      await detectorPromise;

      if (this.componenteDestruido) {
        return;
      }

      this.cargandoDetector = false;
      this.cdr.detectChanges();

      await this.iniciarReconocimiento();

    } catch (error: any) {
      this.cargando = false;
      this.cargandoDetector = false;
      this.inicializacionEnProgreso = false;
      this.camaraInicializada = false;
      this.manejarErrorCamara(error);
      if (!this.componenteDestruido) {
        this.cdr.detectChanges();
      }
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

  private async solicitarPermisoCamara(): Promise<MediaStream> {
    try {
      const constraints = {
        video: {
          width: { ideal: 640, max: 1280 },
          height: { ideal: 480, max: 720 },
          facingMode: 'user',
          frameRate: { ideal: 24, max: 30 }
        },
        audio: false
      };

      return await navigator.mediaDevices.getUserMedia(constraints);
    } catch (error: any) {
      if (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError') {
        this.permisoDenegado = true;
        this.reintentosPermiso++;
      }
      throw error;
    }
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

  private async iniciarDeteccionManos(): Promise<void> {
    if (!this.videoElement?.nativeElement || !this.canvasElement?.nativeElement || this.componenteDestruido) {
      return;
    }

    await this.handDetectionService.iniciarDeteccion(
      this.videoElement.nativeElement,
      this.canvasElement.nativeElement,
      (results: any) => this.onMediaPipeResults(results)
    );
  }

  private onMediaPipeResults(results: any): void {
    if (this.componenteDestruido) return;

    const video = this.videoElement?.nativeElement;
    if (!video || video.readyState < 2) return;

    const nManos = results?.multiHandLandmarks ? results.multiHandLandmarks.length : 0;
    const detectada = nManos > 0;
    const cambio = nManos !== this.manosDetectadas || detectada !== this.manoDetectada;

    this.manosDetectadas = nManos;
    this.manoDetectada = detectada;
    this.ultimosSlotsMP = this.handDetectionService.obtenerLandmarksConSlotsFijos(results);

    if (detectada) {
      this.capturarYEnviarFrame();
    }

    if (cambio) this.refrescarUI();
  }

  private capturarYEnviarFrame(): void {
    if (!this.reconocimientoActivo || this.componenteDestruido) return;

    const ahora = Date.now();
    if (ahora - this.ultimoFrameEnviado < this.minIntervaloEntreFrames) {
      return;
    }

    if (!this.ultimosSlotsMP.some(s => Array.isArray(s) && s.length >= 21)) {
      return;
    }

    const landmarks = this.handDetectionService.convertirSlotsASimplificados(this.ultimosSlotsMP);
    this.reconocimientoService.agregarFrame('', landmarks);
    this.ultimoFrameEnviado = ahora;
  }

  async iniciarReconocimiento(): Promise<void> {
    if (this.componenteDestruido) {
      return;
    }

    try {
      if (!this.videoElement?.nativeElement) {
        throw new Error('Elemento de video no disponible');
      }

      if (!this.camaraActiva || !this.camaraInicializada) {
        throw new Error('Cámara no activa');
      }

      await this.esperarCategorias();

      if (this.componenteDestruido) {
        return;
      }

      if (!this.categoriaId && this.tipoContenido) {
        this.categoriaId = this.determinarCategoriaPorTipo();
        this.reconocimientoService.establecerCategoria(this.categoriaId);
      }

      this.reconocimientoService.iniciarReconocimiento();
      this.reconocimientoActivo = true;
      this.estaProcesando = false;

      this.resetearEstado();

      this.iniciarTemporizador();
      await this.iniciarDeteccionManos();

    } catch (error: any) {
      this.error = 'Error al iniciar';
      this.errorDetalle = error.message;
      this.reconocimientoActivo = false;

      if (!this.componenteDestruido) {
        this.cdr.detectChanges();
      }
    }
  }

  private resetearEstado(): void {
    this.deteccionesConsecutivas = 0;
    this.manosDetectadas = 0;
    this.ultimoFrameEnviado = 0;
    this.confianza = 0;
    this.senaDetectada = '';
    this.manoDetectada = false;
  }

  private procesarResultadoVideo(resultado: ResultadoReconocimientoVideo): void {
    if (!this.reconocimientoActivo || this.componenteDestruido) {
      return;
    }

    this.senaDetectada = resultado.sena_detectada || '';
    this.confianza = resultado.confianza || 0;

    this.verificarDeteccionEstable();

    if (!this.componenteDestruido) {
      this.cdr.detectChanges();
    }
  }

  private verificarDeteccionEstable(): void {
    if (!this.senaDetectada || this.confianza < this.umbralConfianzaMinima) {
      this.deteccionesConsecutivas = 0;
      return;
    }

    this.deteccionesConsecutivas++;

    if (this.deteccionesConsecutivas >= this.umbralDeteccionEstable) {
      this.capturarRespuesta();
    }
  }

  private capturarRespuesta(): void {
    if (this.componenteDestruido) return;

    this.reconocimientoActivo = false;
    this.detenerTemporizador();
    this.reconocimientoService.detenerReconocimiento();

    const senaConfirmada = this.senaDetectada;

    if (this.activarAudio) {
      this.reproducirLetraPorVoz(senaConfirmada);
    }

    const datosResultado = {
      exito: true,
      sena_reconocida: senaConfirmada,
      confianza: this.confianza,
      detecciones: this.deteccionesConsecutivas,
      categoria_id: this.categoriaId,
      tipo_contenido: this.tipoContenido,
      categoria_nombre: this.categoriaSeleccionada?.nombre,
      modelo_usado: this.categoriaSeleccionada?.modelo_nombre
    };

    const retraso = this.activarAudio ? this.RETRASO_EMIT_EXITO_MS : 500;

    this.emitPendiente = setTimeout(() => {
      this.emitPendiente = null;
      if (!this.componenteDestruido) {
        this.resultadoEmitido.emit(datosResultado);
      }
    }, retraso);
  }

  private manejarTiempoAgotado(): void {
    if (this.componenteDestruido) return;

    this.reconocimientoActivo = false;
    this.detenerTemporizador();
    this.reconocimientoService.detenerReconocimiento();

    const datosResultado = {
      exito: false,
      sena_reconocida: this.senaDetectada || '',
      confianza: this.confianza,
      detecciones: this.deteccionesConsecutivas,
      timeout: true,
      categoria_id: this.categoriaId,
      tipo_contenido: this.tipoContenido,
      categoria_nombre: this.categoriaSeleccionada?.nombre,
      modelo_usado: this.categoriaSeleccionada?.modelo_nombre
    };

    this.emitPendiente = setTimeout(() => {
      this.emitPendiente = null;
      if (!this.componenteDestruido) {
        this.resultadoEmitido.emit(datosResultado);
      }
    }, 500);
  }

  private reproducirLetraPorVoz(texto: string): void {
    if (!texto || !window.speechSynthesis) return;

    if (this.colaVoz.length >= 5) {
      this.colaVoz.shift();
    }
    this.colaVoz.push(texto);
    this.procesarColaVoz();
  }

  private procesarColaVoz(): void {
    if (this.hablandoVoz || this.colaVoz.length === 0 || !window.speechSynthesis || this.componenteDestruido) {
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

  private iniciarTemporizador(): void {
    this.detenerTemporizador();
    this.temporizador = this.tiempoInicial;

    this.intervaloTemporizador = setInterval(() => {
      if (this.componenteDestruido) {
        this.detenerTemporizador();
        return;
      }

      this.temporizador--;

      this.ngZone.run(() => {
        if (!this.componenteDestruido) {
          this.cdr.markForCheck();
        }
      });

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

  detenerCamara(): void {
    this.detenerTodo();
  }

  detenerTodo(): void {
    this.detenerTodoInmediatamente();
  }

  reiniciarReconocimiento(): void {
    if (this.componenteDestruido) return;

    this.detenerTemporizador();
    this.reconocimientoService.detenerReconocimiento();

    this.reconocimientoActivo = false;
    this.estaProcesando = false;
    this.resetearEstado();

    setTimeout(() => {
      if (this.camaraActiva && this.camaraInicializada && !this.cargando && !this.componenteDestruido) {
        this.iniciarReconocimiento();
      }
    }, 500);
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
    if (this.confianza >= 0.7) return '#4caf50';
    if (this.confianza >= 0.5) return '#ff9800';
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
    return this.senaObjetivo.toUpperCase() === 'J' || this.senaObjetivo.toUpperCase() === 'Ñ';
  }

  get progresoDeteccion(): number {
    return Math.min((this.deteccionesConsecutivas / this.umbralDeteccionEstable) * 100, 100);
  }
}