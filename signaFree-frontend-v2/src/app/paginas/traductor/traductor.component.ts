import { Component, ElementRef, ViewChild, OnInit, OnDestroy, AfterViewInit, NgZone, ChangeDetectorRef, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import {
  TraductorService,
  ConfiguracionTraduccion,
  RespuestaAPI,
  ModeloActivoTraductor,
} from '../../servicios/traductor.service';
import { HandDetectionService } from '../../servicios/hand-detection.service';
import { RecursosSenasService, RecursoSena } from '../../servicios/recursos-senas.service';
import { ReconocimientoService } from '../../servicios/reconocimiento.service';
import { CategoriaService, Categoria } from '../../servicios/categoria.service';
import { AlertasService } from '../../servicios/alertas.service';

type Fase = 'posicionando' | 'cuenta' | 'grabando' | 'procesando';
type TipoCaptura = 'auto' | 'dinamica' | 'estatica';

@Component({
  selector: 'app-traductor',
  templateUrl: './traductor.component.html',
  styleUrls: ['./traductor.component.scss'],
  standalone: false,
})
export class TraductorComponent implements OnInit, OnDestroy, AfterViewInit {
  private readonly alertas = inject(AlertasService);
  @ViewChild('videoElement', { static: false }) videoElement!: ElementRef<HTMLVideoElement>;
  @ViewChild('canvasElement', { static: false }) canvasElement!: ElementRef<HTMLCanvasElement>;

  modoActual: 'voz-a-senas' | 'senas-a-texto' = 'voz-a-senas';
  camaraActiva = false;
  cargandoDetector = false;
  iniciandoCamara = false;
  procesando = false;
  error: string | null = null;
  escuchando = false;
  textoManual = '';

  soporteNavegador = { voz: false, sintesis: false, camara: false };

  configuracion: ConfiguracionTraduccion = {
    activarAudio: true,
    confianza_minima: 0.30,
    velocidadReproduccion: 2000,
    modelo_id: null,
    categoria_id: undefined,
  };

  modelosActivos: ModeloActivoTraductor[] = [];
  modeloSeleccionadoId: number | null = null;
  cargandoModelos = false;

  categoriasDisponibles: Categoria[] = [];
  categoriaSeleccionadaId: number | null = null;
  cargandoCategorias = false;

  tipoCaptura: TipoCaptura = 'auto';

  senasVisuales: RecursoSena[] = [];
  indiceActual = 0;
  reproduciendo = false;
  intervaloReproduccion: any = null;
  resultadoReconocimiento: any = null;
  textoReconocido = '';
  historicoLetras: string[] = [];

  stream: MediaStream | null = null;
  manoDetectada = false;
  confianzaDeteccion = 0;

  traduciendo = false;
  fase: Fase = 'posicionando';
  cuenta = 3;
  posicionOk = false;
  progresoCaptura = 0;
  segundosRestantes = 0;

  private readonly MS_POSICION_ESTABLE = 1000;
  private readonly DURACION_DINAMICA_MS = 4000;
  private readonly FRAMES_DINAMICA = 16;
  private readonly MIN_FRAMES_CAPTURA = 3;
  private readonly MAX_FRAMES_SIN_POSICION = 10;
  private readonly RETRASO_REINICIO_MS = 2000;
  private readonly CONFIANZA_MINIMA = 0.30;

  private posicionOkDesde = 0;
  private framesSinPosicion = 0;
  private framesCaptura: any[] = [];
  private timerCuenta: any = null;
  private timerCaptura: any = null;
  private timerProgreso: any = null;
  private timerReinicio: any = null;

  private ultimosSlotsMP: any[] = [[], []];

  private colaVoz: string[] = [];
  private hablandoVoz = false;

  constructor(
    private traductorSvc: TraductorService,
    private handDetectionSvc: HandDetectionService,
    private reconocimientoSvc: ReconocimientoService,
    private recursosSvc: RecursosSenasService,
    private categoriaSvc: CategoriaService,
    private ngZone: NgZone,
    private cdr: ChangeDetectorRef
  ) {
    this.verificarSoporteNavegador();
  }

  ngOnInit(): void {
    const precargar = () => this.handDetectionSvc.precargar().catch(() => { });
    if ('requestIdleCallback' in window) {
      (window as any).requestIdleCallback(precargar);
    } else {
      setTimeout(precargar, 0);
    }

    this.reconocimientoSvc.establecerModelo(null);
    this.reconocimientoSvc.establecerCategoria(null);
    this.reconocimientoSvc.establecerSenaEsperada(null);
    this.reconocimientoSvc.establecerTipoSenaForzado(null);
    this.cargarModelosActivos();
    this.cargarCategoriasDisponibles();
  }

  ngAfterViewInit(): void { }

  ngOnDestroy(): void {
    this.detenerCamara();
    this.detenerReproduccion();
    this.reconocimientoSvc.establecerModelo(null);
    this.reconocimientoSvc.establecerCategoria(null);
    this.reconocimientoSvc.establecerSenaEsperada(null);
    this.reconocimientoSvc.establecerTipoSenaForzado(null);
    this.detenerColaVoz();
  }

  private refrescarUI(): void {
    this.ngZone.run(() => this.cdr.detectChanges());
  }

  cargarModelosActivos(): void {
    this.cargandoModelos = true;

    this.traductorSvc.obtenerModelosActivos().subscribe({
      next: (res: RespuestaAPI) => {
        this.modelosActivos = res.exito && Array.isArray(res.datos?.modelos)
          ? res.datos.modelos
          : [];

        if (
          this.modeloSeleccionadoId !== null &&
          !this.modelosActivos.some(m => m.id === this.modeloSeleccionadoId)
        ) {
          this.aplicarModelo(null);
        }

        this.cargandoModelos = false;
      },
      error: (err) => {
        this.modelosActivos = [];
        this.cargandoModelos = false;
        this.error = err.message || 'No se pudieron cargar los modelos activos';
      },
    });
  }

  seleccionarModelo(valor: string): void {
    const id = valor ? Number(valor) : null;
    this.aplicarModelo(id !== null && !isNaN(id) ? id : null);
  }

  private aplicarModelo(id: number | null): void {
    this.modeloSeleccionadoId = id;
    this.configuracion = { ...this.configuracion, modelo_id: id };
    this.reconocimientoSvc.establecerModelo(id);
  }

  get modeloSeleccionado(): ModeloActivoTraductor | null {
    if (this.modeloSeleccionadoId === null) return null;
    return this.modelosActivos.find(m => m.id === this.modeloSeleccionadoId) ?? null;
  }

  etiquetaModelo(m: ModeloActivoTraductor): string {
    const acc = Math.round((m.accuracy || 0) * 100);
    return `${m.nombre} · ${acc}% · ${m.num_clases} clases`;
  }

  private cargarCategoriasDisponibles(): void {
    this.cargandoCategorias = true;

    firstValueFrom(this.categoriaSvc.listarCategoriasConModelos())
      .then((response: any) => {
        if (response?.exito && Array.isArray(response.datos)) {
          this.categoriasDisponibles = response.datos.filter((cat: Categoria) => cat.activa);
        } else {
          this.categoriasDisponibles = [];
        }

        if (
          this.categoriaSeleccionadaId !== null &&
          !this.categoriasDisponibles.some(c => c.id === this.categoriaSeleccionadaId)
        ) {
          this.aplicarCategoria(null);
        }

        this.cargandoCategorias = false;
        this.cdr.detectChanges();
      })
      .catch(() => {
        this.categoriasDisponibles = [];
        this.cargandoCategorias = false;
        this.cdr.detectChanges();
      });
  }

  etiquetaCategoria(c: Categoria): string {
    return c.tiene_modelo ? c.nombre : `${c.nombre} (sin modelo)`;
  }

  seleccionarCategoria(valor: string): void {
    const id = valor ? Number(valor) : null;
    this.aplicarCategoria(id !== null && !isNaN(id) ? id : null);
  }

  private aplicarCategoria(id: number | null): void {
    this.categoriaSeleccionadaId = id;
    this.configuracion = { ...this.configuracion, categoria_id: id ?? undefined };
    this.reconocimientoSvc.establecerCategoria(id);
  }

  get categoriaSeleccionada(): Categoria | null {
    if (this.categoriaSeleccionadaId === null) return null;
    return this.categoriasDisponibles.find(c => c.id === this.categoriaSeleccionadaId) ?? null;
  }

  seleccionarTipoCaptura(valor: string): void {
    if (valor === 'estatica') {
      this.tipoCaptura = 'estatica';
    } else if (valor === 'dinamica') {
      this.tipoCaptura = 'dinamica';
    } else {
      this.tipoCaptura = 'auto';
    }
    this.reconocimientoSvc.establecerTipoSenaForzado(this.tipoForzado);
  }

  private get tipoForzado(): 'ESTATICA' | 'DINAMICA' | null {
    if (this.tipoCaptura === 'estatica') return 'ESTATICA';
    if (this.tipoCaptura === 'dinamica') return 'DINAMICA';
    return null;
  }

  get duracionCapturaMs(): number {
    return this.DURACION_DINAMICA_MS;
  }

  get framesAEnviar(): number {
    return this.FRAMES_DINAMICA;
  }

  cambiarModo(nuevo: 'voz-a-senas' | 'senas-a-texto'): void {
    this.modoActual = nuevo;
    this.limpiarResultados();
    this.error = null;

    if (nuevo === 'voz-a-senas' && this.camaraActiva) {
      this.detenerCamara();
    }
  }

  private limpiarResultados(): void {
    this.detenerReproduccion();
    this.senasVisuales = [];
    this.indiceActual = 0;
    this.resultadoReconocimiento = null;
    this.textoReconocido = '';
    this.historicoLetras = [];
  }

  iniciarReconocimientoVoz(): void {
    this.error = null;
    const w = window as any;
    const SpeechRecognition = w.SpeechRecognition || w.webkitSpeechRecognition;

    if (!SpeechRecognition) {
      this.error = 'Reconocimiento de voz no soportado en este navegador';
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = 'es-PE';
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    recognition.continuous = false;

    recognition.onresult = (e: any) => {
      this.ngZone.run(() => {
        const resultado = e.results[e.results.length - 1];
        const textoReconocido = resultado[0].transcript;
        this.textoManual = textoReconocido;

        if (resultado.isFinal) {
          this.escuchando = false;
          setTimeout(() => this.traducirVozASenas(), 100);
        }
      });
    };

    recognition.onerror = (e: any) => {
      this.error = `Error: ${e.error === 'no-speech' ? 'No se detectó voz' : e.error}`;
      this.escuchando = false;
    };

    recognition.onend = () => {
      this.escuchando = false;
    };

    try {
      recognition.start();
      this.escuchando = true;
    } catch (err: any) {
      this.error = 'No se pudo iniciar el reconocimiento de voz';
      this.escuchando = false;
    }
  }

  traducirVozASenas(): void {
    if (!this.textoManual.trim()) {
      this.error = 'Escribe algo para traducir';
      return;
    }

    this.procesando = true;
    this.error = null;
    this.detenerReproduccion();

    this.traductorSvc.traducirVozASenas(this.textoManual).subscribe({
      next: (response) => {
        if (response.exito && response.datos) {
          this.procesarTraduccionVoz(response.datos);
        } else {
          this.error = response.mensaje || 'Error en la traducción';
          this.procesando = false;
        }
      },
      error: (err) => {
        this.error = err.message || 'Error al conectar con el servidor';
        this.procesando = false;
      },
    });
  }

  private procesarTraduccionVoz(datos: any): void {
    try {
      this.senasVisuales = this.recursosSvc.textoASenas(this.textoManual);
      if (this.senasVisuales.length === 0) {
        this.error = 'No se encontraron recursos visuales para este texto';
        this.procesando = false;
        return;
      }
      this.indiceActual = 0;
      this.procesando = false;
      this.iniciarReproduccion();
    } catch (err: any) {
      this.error = `Error al traducir: ${err.message}`;
      this.procesando = false;
    }
  }

  iniciarReproduccion(): void {
    if (this.senasVisuales.length === 0) return;
    this.reproduciendo = true;
    this.indiceActual = 0;

    this.intervaloReproduccion = setInterval(() => {
      this.indiceActual++;
      if (this.indiceActual >= this.senasVisuales.length) {
        this.detenerReproduccion();
      }
    }, this.configuracion.velocidadReproduccion || 2000);
  }

  detenerReproduccion(): void {
    this.reproduciendo = false;
    if (this.intervaloReproduccion) {
      clearInterval(this.intervaloReproduccion);
      this.intervaloReproduccion = null;
    }
  }

  irASena(indice: number): void {
    if (indice >= 0 && indice < this.senasVisuales.length) {
      this.indiceActual = indice;
      this.detenerReproduccion();
    }
  }

  siguiente(): void {
    if (this.indiceActual < this.senasVisuales.length - 1) {
      this.indiceActual++;
    }
  }

  anterior(): void {
    if (this.indiceActual > 0) {
      this.indiceActual--;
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

  async iniciarCamara(): Promise<void> {
    if (this.iniciandoCamara || this.camaraActiva) return;

    this.error = null;

    if (!this.soporteNavegador.camara) {
      this.error = 'Tu navegador no soporta acceso a la cámara';
      return;
    }

    this.iniciandoCamara = true;
    this.cargandoDetector = true;

    const detectorPromise = this.handDetectionSvc.precargar();
    detectorPromise.catch(() => { });

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640, max: 1280 },
          height: { ideal: 480, max: 720 },
          facingMode: 'user',
          frameRate: { ideal: 24, max: 30 },
        },
        audio: false,
      });

      const video = this.videoElement.nativeElement;
      const canvas = this.canvasElement.nativeElement;
      video.srcObject = this.stream;

      await this.esperarVideoListo(video);
      await video.play();

      canvas.width = video.videoWidth || 640;
      canvas.height = video.videoHeight || 480;

      this.camaraActiva = true;
      this.cdr.detectChanges();

      await detectorPromise;

      await this.handDetectionSvc.iniciarDeteccion(
        video,
        canvas,
        (results: any) => this.onMediaPipeResults(results)
      );

      this.cargandoDetector = false;
      this.cdr.detectChanges();
    } catch (err: any) {
      this.cargandoDetector = false;

      if (this.stream) {
        this.stream.getTracks().forEach(track => track.stop());
        this.stream = null;
      }

      this.error = err?.name === 'NotAllowedError' || err?.name === 'NotFoundError' || err?.name === 'NotReadableError'
        ? `Error al acceder a la cámara: ${err.message}`
        : 'Error al inicializar detección de manos';
      this.camaraActiva = false;
      this.cdr.detectChanges();
    } finally {
      this.iniciandoCamara = false;
    }
  }

  private onMediaPipeResults(results: any): void {
    const video = this.videoElement?.nativeElement;
    if (!video || video.readyState < 2) return;

    const mano = this.handDetectionSvc.verificarManoDetectada(results);
    this.ultimosSlotsMP = this.handDetectionSvc.obtenerLandmarksConSlotsFijos(results);

    if (mano !== this.manoDetectada) {
      this.manoDetectada = mano;
      this.refrescarUI();
    }

    if (this.traduciendo) {
      this.procesarFase(results);
    }
  }

  private procesarFase(results: any): void {
    const ok = this.posicionCorrecta(results);

    switch (this.fase) {
      case 'posicionando': {
        if (this.posicionOk !== ok) {
          this.posicionOk = ok;
          this.refrescarUI();
        }
        if (ok) {
          if (!this.posicionOkDesde) this.posicionOkDesde = Date.now();
          if (Date.now() - this.posicionOkDesde >= this.MS_POSICION_ESTABLE) {
            this.ngZone.run(() => this.iniciarCuenta());
          }
        } else {
          this.posicionOkDesde = 0;
        }
        break;
      }
      case 'cuenta': {
        if (ok) {
          this.framesSinPosicion = 0;
        } else if (++this.framesSinPosicion > this.MAX_FRAMES_SIN_POSICION) {
          this.ngZone.run(() => this.reiniciarFases());
        }
        break;
      }
      case 'grabando': {
        if (this.ultimosSlotsMP.some(s => Array.isArray(s) && s.length >= 21)) {
          this.framesCaptura.push({
            frame_base64: '',
            timestamp: Date.now(),
            landmarks: this.handDetectionSvc.convertirSlotsASimplificados(this.ultimosSlotsMP)
          });
        }
        break;
      }
    }
  }

  private posicionCorrecta(results: any): boolean {
    const manos: any[] = results?.multiHandLandmarks ?? [];
    if (manos.length < 1) return false;
    if (!this.handDetectionSvc.verificarManoDetectada(results)) return false;

    return manos.every(m =>
      m.every((p: any) => p.x > 0.03 && p.x < 0.97 && p.y > 0.03 && p.y < 0.97)
    );
  }

  toggleTraduccion(): void {
    if (this.traduciendo) {
      this.detenerTraduccion();
    } else {
      this.iniciarTraduccion();
    }
  }

  private iniciarTraduccion(): void {
    if (!this.camaraActiva) {
      this.error = 'Primero debes iniciar la cámara';
      return;
    }

    if (this.cargandoDetector) {
      this.error = 'El detector de manos aún se está preparando. Espera un momento.';
      return;
    }

    this.error = null;
    this.reconocimientoSvc.establecerModelo(this.modeloSeleccionadoId);
    this.reconocimientoSvc.establecerCategoria(this.categoriaSeleccionadaId);
    this.reconocimientoSvc.establecerSenaEsperada(null);
    this.reconocimientoSvc.establecerTipoSenaForzado(this.tipoForzado);

    this.traduciendo = true;
    this.reiniciarFases();
  }

  private detenerTraduccion(): void {
    this.traduciendo = false;
    this.limpiarTimers();
    this.fase = 'posicionando';
    this.cuenta = 3;
    this.posicionOk = false;
    this.posicionOkDesde = 0;
    this.framesSinPosicion = 0;
    this.framesCaptura = [];
    this.progresoCaptura = 0;
    this.segundosRestantes = 0;
    this.handDetectionSvc.setDibujarLandmarks(true);
    this.cdr.detectChanges();
  }

  private limpiarTimers(): void {
    if (this.timerCuenta) {
      clearInterval(this.timerCuenta);
      this.timerCuenta = null;
    }
    if (this.timerCaptura) {
      clearTimeout(this.timerCaptura);
      this.timerCaptura = null;
    }
    if (this.timerProgreso) {
      clearInterval(this.timerProgreso);
      this.timerProgreso = null;
    }
    if (this.timerReinicio) {
      clearTimeout(this.timerReinicio);
      this.timerReinicio = null;
    }
  }

  private reiniciarFases(): void {
    this.limpiarTimers();
    this.fase = 'posicionando';
    this.cuenta = 3;
    this.posicionOk = false;
    this.posicionOkDesde = 0;
    this.framesSinPosicion = 0;
    this.framesCaptura = [];
    this.progresoCaptura = 0;
    this.segundosRestantes = 0;
    this.handDetectionSvc.setDibujarLandmarks(true);
    this.cdr.detectChanges();
  }

  private iniciarCuenta(): void {
    this.fase = 'cuenta';
    this.cuenta = 3;
    this.framesSinPosicion = 0;
    this.handDetectionSvc.setDibujarLandmarks(false);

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

  private iniciarCaptura(): void {
    const duracion = this.duracionCapturaMs;

    this.error = null;
    this.fase = 'grabando';
    this.framesCaptura = [];
    this.progresoCaptura = 0;
    this.segundosRestantes = Math.ceil(duracion / 1000);

    const inicio = Date.now();
    if (this.timerProgreso) clearInterval(this.timerProgreso);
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

  private muestrear(frames: any[], n: number): any[] {
    if (frames.length <= n) return [...frames];
    const paso = (frames.length - 1) / (n - 1);
    return Array.from({ length: n }, (_, i) => frames[Math.round(i * paso)]);
  }

  private finalizarCaptura(): void {
    if (this.timerProgreso) {
      clearInterval(this.timerProgreso);
      this.timerProgreso = null;
    }

    this.ngZone.run(() => {
      if (!this.traduciendo) return;

      if (this.framesCaptura.length < this.MIN_FRAMES_CAPTURA) {
        this.error = 'No se detectaron tus manos. Intenta de nuevo.';
        this.programarReinicio();
        return;
      }

      this.fase = 'procesando';
      this.handDetectionSvc.setDibujarLandmarks(false);
      this.cdr.detectChanges();

      const frames = this.muestrear(this.framesCaptura, this.framesAEnviar);

      this.reconocimientoSvc
        .procesarSecuenciaFrames(frames, this.categoriaSeleccionadaId ?? undefined)
        .subscribe({
          next: (resp) => this.ngZone.run(() => this.manejarRespuesta(resp)),
          error: (err) => this.ngZone.run(() => {
            this.error = err?.message || 'No se pudo procesar. Intenta de nuevo.';
            this.programarReinicio();
          })
        });
    });
  }

  private manejarRespuesta(resp: any): void {
    if (!this.traduciendo) return;

    const datos = resp?.datos;

    if (!resp?.exito || !datos) {
      this.error = resp?.mensaje || 'No se pudo reconocer la seña. Intenta de nuevo.';
      this.programarReinicio();
      return;
    }

    let conf = Number(datos.confianza ?? 0);
    if (!isFinite(conf)) conf = 0;
    if (conf > 1) conf = conf / 100;

    const sena = (datos.sena_detectada || '').toString().trim();

    this.resultadoReconocimiento = {
      ...datos,
      confianza: conf,
      texto_traducido: sena || '?'
    };
    this.confianzaDeteccion = conf;

    if (!sena || sena.toLowerCase() === 'desconocido' || conf < this.CONFIANZA_MINIMA) {
      this.error = 'Seña no reconocida con claridad. Intenta de nuevo.';
      this.programarReinicio();
      return;
    }

    this.error = null;
    this.historicoLetras.push(sena);
    this.textoReconocido = this.historicoLetras.join(' ');

    if (this.configuracion.activarAudio) {
      this.reproducirLetraPorVoz(sena);
    }

    this.programarReinicio();
  }

  private programarReinicio(): void {
    this.handDetectionSvc.setDibujarLandmarks(true);
    this.fase = 'posicionando';
    this.posicionOk = false;
    this.posicionOkDesde = 0;
    this.cdr.detectChanges();

    this.timerReinicio = setTimeout(() => {
      this.timerReinicio = null;
      if (this.traduciendo) {
        this.ngZone.run(() => this.reiniciarFases());
      }
    }, this.RETRASO_REINICIO_MS);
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

  probarConexionServidor(): void {
    this.traductorSvc.obtenerEstadoReconocedor().subscribe({
      next: (estado) => {
        this.alertas.exito(`Servidor conectado: ${estado.estado}\nModelo: ${estado.arquitectura}`);
      },
      error: (err) => {
        this.alertas.error('Error conectando al servidor: ' + err.message);
      },
    });
  }

  limpiarTexto(): void {
    this.historicoLetras = [];
    this.textoReconocido = '';
    this.resultadoReconocimiento = null;
  }

  borrarUltima(): void {
    if (this.historicoLetras.length > 0) {
      this.historicoLetras.pop();
      this.textoReconocido = this.historicoLetras.join(' ');
    } else {
      this.textoReconocido = '';
    }
  }

  detenerCamara(): void {
    this.detenerTraduccion();
    this.handDetectionSvc.detenerDeteccion().catch(() => { });
    this.reconocimientoSvc.detenerReconocimiento();
    this.detenerColaVoz();

    if (this.stream) {
      this.stream.getTracks().forEach((track) => track.stop());
      this.stream = null;
    }

    if (this.videoElement?.nativeElement) {
      const videoEl = this.videoElement.nativeElement;
      videoEl.srcObject = null;
      videoEl.pause();
      videoEl.load();
    }

    this.camaraActiva = false;
    this.cargandoDetector = false;
    this.manoDetectada = false;
    this.confianzaDeteccion = 0;
    this.ultimosSlotsMP = [[], []];
  }

  obtenerClaseConfianza(confianza: number): string {
    if (confianza >= 0.7) return 'bg-success';
    if (confianza >= 0.5) return 'bg-warning text-dark';
    return 'bg-danger';
  }

  verificarSoporteNavegador(): void {
    this.soporteNavegador = this.traductorSvc.validarSoporteNavegador();
  }

  get senaActual(): RecursoSena | null {
    return this.senasVisuales[this.indiceActual] || null;
  }

  get progreso(): number {
    if (this.senasVisuales.length === 0) return 0;
    return ((this.indiceActual + 1) / this.senasVisuales.length) * 100;
  }
}