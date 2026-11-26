import { Injectable, NgZone } from '@angular/core';

const MEDIAPIPE_HANDS_VERSION = '0.4.1675469240';
const RUTA_LOCAL_MEDIAPIPE = '/assets/mediapipe/hands/';

declare global {
  interface Window {
    Hands?: any;
    HAND_CONNECTIONS?: any;
    drawConnectors?: any;
    drawLandmarks?: any;
    Camera?: any;
    SelfieSegmentation?: any;
  }
}

export type EstadoEncuadre = 'ok' | 'sin-mano' | 'muy-cerca' | 'incompleto';

export interface OpcionesDeteccion {
  modelComplexity: 0 | 1;
  minDetectionConfidence: number;
  minTrackingConfidence: number;
  maxNumHands: number;
}

@Injectable({
  providedIn: 'root'
})
export class HandDetectionService {
  private hands: any = null;
  private canvasCtx: CanvasRenderingContext2D | null = null;
  private videoElement: HTMLVideoElement | null = null;
  private canvasElement: HTMLCanvasElement | null = null;
  private isInitialized: boolean = false;
  private isDetecting: boolean = false;
  private onResultsCallback: ((results: any) => void) | null = null;
  private animationFrameId: number | null = null;
  private envioEnCurso: Promise<void> | null = null;
  private cerrando: boolean = false;
  private avisoDrawingUtilsMostrado: boolean = false;
  private dibujarActivo: boolean = true;

  private ultimosResultados: any = null;
  private ultimoResultadoMs: number = 0;
  private inicioEnvioMs: number = 0;
  private ultimoTiempoVideo: number = -1;
  private ultimoTiempoDibujado: number = -1;
  private huboResultado: boolean = false;
  private recuperando: boolean = false;
  private calentado: boolean = false;
  private inicializando: Promise<any> | null = null;
  private precarga: Promise<void> | null = null;
  private reinicios: number = 0;

  private intervaloMinimoEnvioMs: number = 0;
  private ultimoEnvioMs: number = 0;
  private ultimaManoMs: number = 0;

  private opciones: OpcionesDeteccion;
  private umbralMano: number;

  private avisoMarcoMostrado: boolean = false;
  private tamanoManoSuavizado: number = 0;
  private ultimoLogTamanoMs: number = 0;

  private manosEsperadas: 1 | 2 = 2;

  private readonly TIMEOUT_ENVIO_MS = 3000;
  private readonly TIMEOUT_CALENTADO_MS = 10000;
  private readonly TIMEOUT_PRIMER_ENVIO_MS = 45000;
  private readonly VIGENCIA_RESULTADOS_MS = 500;
  private readonly MAX_REINICIOS = 2;
  private readonly MARGEN_BORDE = 0.02;
  private readonly TAMANO_MAX_MANO = 0.65;
  private readonly TAMANO_MIN_MANO = 0.07;
  private readonly RATIO_MIN_MANO_SECUNDARIA = 0.75;

  private readonly ASPECTO_REFERENCIA = 16 / 9;
  private readonly TOLERANCIA_ASPECTO = 0.02;

  private readonly TAMANO_MANO_REFERENCIA = 0;
  private readonly LOG_TAMANO_MANO = true;
  private readonly FACTOR_ESCALA_MIN = 0.7;
  private readonly FACTOR_ESCALA_MAX = 2.5;
  private readonly ZONA_MUERTA_ESCALA = 0.08;
  private readonly SUAVIZADO_TAMANO = 0.15;

  constructor(private ngZone: NgZone) {
    const esMovil = this.esDispositivoMovil();
    this.opciones = {
      modelComplexity: 1,
      minDetectionConfidence: 0.3,
      minTrackingConfidence: 0.3,
      maxNumHands: 4
    };
    this.umbralMano = esMovil ? 0.45 : 0.5;
  }

  private esDispositivoMovil(): boolean {
    if (typeof window === 'undefined') return false;
    const pantallaChica = window.matchMedia?.('(max-width: 768px)').matches ?? false;
    const tactil = (navigator.maxTouchPoints || 0) > 0;
    return pantallaChica && tactil;
  }

  setDibujarLandmarks(valor: boolean): void {
    this.dibujarActivo = valor;
  }

  setManosEsperadas(n: 1 | 2): void {
    this.manosEsperadas = n;
  }

  setIntervaloMinimoEnvio(ms: number): void {
    this.intervaloMinimoEnvioMs = Math.max(0, ms);
  }

  setUmbralMano(valor: number): void {
    this.umbralMano = Math.min(1, Math.max(0, valor));
  }

  obtenerUmbralMano(): number {
    return this.umbralMano;
  }

  setOpcionesDeteccion(parcial: Partial<OpcionesDeteccion>): void {
    this.opciones = { ...this.opciones, ...parcial };
    if (this.hands && this.isInitialized) {
      try {
        this.hands.setOptions(this.opciones);
      } catch (error) {
        console.warn('No se pudieron aplicar las opciones del detector:', error);
      }
    }
  }

  obtenerOpcionesDeteccion(): OpcionesDeteccion {
    return { ...this.opciones };
  }

  msSinMano(): number {
    return performance.now() - this.ultimaManoMs;
  }

  obtenerAspectoVideo(): number {
    const video = this.videoElement;
    if (!video || !video.videoWidth || !video.videoHeight) return 0;
    return video.videoWidth / video.videoHeight;
  }

  precargar(): Promise<void> {
    if (this.calentado && this.hands && this.isInitialized) {
      return Promise.resolve();
    }
    if (!this.precarga) {
      this.precarga = this.ejecutarPrecarga().finally(() => {
        this.precarga = null;
      });
    }
    return this.precarga;
  }

  private async ejecutarPrecarga(): Promise<void> {
    await this.inicializarDetector();
    if (this.calentado || !this.hands) return;

    const lienzo = document.createElement('canvas');
    lienzo.width = 256;
    lienzo.height = 256;
    const ctx = lienzo.getContext('2d');
    if (ctx) {
      ctx.fillStyle = '#000';
      ctx.fillRect(0, 0, 256, 256);
    }

    try {
      await this.ngZone.runOutsideAngular(() => this.hands.send({ image: lienzo }));
      this.calentado = true;
    } catch (error) {
      console.warn('No se pudo calentar el detector:', error);
    }
  }

  inicializarDetector(): Promise<any> {
    if (this.hands && this.isInitialized) {
      return Promise.resolve(this.hands);
    }
    if (!this.inicializando) {
      this.inicializando = this.crearDetector().finally(() => {
        this.inicializando = null;
      });
    }
    return this.inicializando;
  }

  private async crearDetector(): Promise<any> {
    const HandsClass = (window as any).Hands;
    if (!HandsClass) {
      throw new Error(
        'MediaPipe Hands no está disponible. Verifica que el script se cargue en index.html antes de Angular.'
      );
    }

    try {
      const hands = this.ngZone.runOutsideAngular(() => new HandsClass({
        locateFile: (file: string) => {
          if (RUTA_LOCAL_MEDIAPIPE) {
            return `${RUTA_LOCAL_MEDIAPIPE}${file}`;
          }
          return `https://cdn.jsdelivr.net/npm/@mediapipe/hands@${MEDIAPIPE_HANDS_VERSION}/${file}`;
        }
      }));

      hands.setOptions(this.opciones);

      hands.onResults((results: any) => this.alRecibirResultados(results));

      await this.ngZone.runOutsideAngular(() => hands.initialize());

      this.hands = hands;
      this.isInitialized = true;
      return hands;
    } catch (error) {
      console.error('Error inicializando detector:', error);
      this.hands = null;
      this.isInitialized = false;
      throw error;
    }
  }

  async iniciarDeteccion(
    videoElement: HTMLVideoElement,
    canvasElement: HTMLCanvasElement,
    onResultsCallback?: (results: any) => void
  ): Promise<void> {
    if (this.isDetecting) {
      await this.detenerDeteccion();
    }

    this.cerrando = false;

    await this.precargar();

    this.videoElement = videoElement;
    this.canvasElement = canvasElement;
    this.canvasCtx = canvasElement.getContext('2d');
    this.onResultsCallback = onResultsCallback || null;
    this.ultimosResultados = null;
    this.ultimoResultadoMs = 0;
    this.ultimaManoMs = performance.now();
    this.ultimoTiempoVideo = -1;
    this.ultimoTiempoDibujado = -1;
    this.huboResultado = false;
    this.recuperando = false;
    this.avisoMarcoMostrado = false;
    this.tamanoManoSuavizado = 0;
    this.ultimoLogTamanoMs = 0;

    if (!this.canvasCtx) {
      throw new Error('No se pudo obtener el contexto 2D del canvas');
    }

    this.ajustarTamañoCanvas();

    this.isDetecting = true;
    this.ngZone.runOutsideAngular(() => this.procesarFrames());
  }

  private tamanoMano(mano: any[]): number {
    const aspecto = this.obtenerAspectoVideo() || 1;
    const dist = (a: any, b: any) => Math.hypot((a.x - b.x) * aspecto, a.y - b.y);
    return (dist(mano[0], mano[9]) + dist(mano[5], mano[17])) / 2;
  }

  private filtrarManosPrincipales(results: any): any {
    const lms: any[][] = results?.multiHandLandmarks ?? [];
    if (lms.length === 0) return results;

    const handedness: any[] = results?.multiHandedness ?? [];

    const candidatas = lms
      .map((mano, i) => ({
        mano,
        lateralidad: handedness[i],
        tamano: mano.length >= 21 ? this.tamanoMano(mano) : 0
      }))
      .filter(c => c.tamano >= this.TAMANO_MIN_MANO)
      .sort((a, b) => b.tamano - a.tamano);

    if (candidatas.length === 0) {
      return { ...results, multiHandLandmarks: [], multiHandedness: [] };
    }

    const mayor = candidatas[0].tamano;
    const elegidas = candidatas
      .filter((c, idx) => idx === 0 || c.tamano >= mayor * this.RATIO_MIN_MANO_SECUNDARIA)
      .slice(0, this.manosEsperadas);

    return {
      ...results,
      multiHandLandmarks: elegidas.map(c => c.mano),
      multiHandedness: elegidas.map(c => c.lateralidad)
    };
  }

  private alRecibirResultados(resultsCrudos: any): void {
    if (!this.isDetecting || this.cerrando) return;

    const results = this.filtrarManosPrincipales(resultsCrudos);

    this.huboResultado = true;
    this.reinicios = 0;
    this.ultimosResultados = results;
    this.ultimoResultadoMs = performance.now();

    if (results?.multiHandLandmarks && results.multiHandLandmarks.length > 0) {
      this.ultimaManoMs = this.ultimoResultadoMs;
    }

    const callback = this.onResultsCallback;
    if (callback) {
      this.ngZone.runOutsideAngular(() => callback(results));
    }
  }

  private ajustarTamañoCanvas(): void {
    if (!this.videoElement || !this.canvasElement) return;

    const canvas = this.canvasElement;
    const ancho = this.videoElement.videoWidth;
    const alto = this.videoElement.videoHeight;

    if (ancho > 0 && alto > 0) {
      if (canvas.width !== ancho) canvas.width = ancho;
      if (canvas.height !== alto) canvas.height = alto;
    } else if (canvas.width === 0 || canvas.height === 0) {
      canvas.width = 640;
      canvas.height = 480;
    }
  }

  private procesarFrames(): void {
    const detectar = () => {
      if (!this.isDetecting || this.cerrando || !this.videoElement) {
        return;
      }

      const video = this.videoElement;

      this.ajustarTamañoCanvas();
      this.dibujarFrame();

      if (this.envioEnCurso && this.reinicios < this.MAX_REINICIOS) {
        const limite = this.huboResultado
          ? this.TIMEOUT_ENVIO_MS
          : (this.calentado ? this.TIMEOUT_CALENTADO_MS : this.TIMEOUT_PRIMER_ENVIO_MS);
        if (performance.now() - this.inicioEnvioMs > limite) {
          void this.recuperarDetector();
        }
      }

      const ahora = performance.now();

      if (
        this.hands &&
        !this.envioEnCurso &&
        !this.recuperando &&
        ahora - this.ultimoEnvioMs >= this.intervaloMinimoEnvioMs &&
        video.readyState === video.HAVE_ENOUGH_DATA &&
        video.currentTime !== this.ultimoTiempoVideo
      ) {
        this.ultimoTiempoVideo = video.currentTime;
        this.inicioEnvioMs = ahora;
        this.ultimoEnvioMs = ahora;

        const envio: Promise<void> = this.hands.send({ image: video })
          .catch((error: any) => {
            console.warn('Error enviando frame a MediaPipe:', error);
          })
          .finally(() => {
            if (this.envioEnCurso === envio) {
              this.envioEnCurso = null;
            }
          });

        this.envioEnCurso = envio;
      }

      if (this.isDetecting && !this.cerrando) {
        this.animationFrameId = requestAnimationFrame(detectar);
      }
    };

    detectar();
  }

  private async recuperarDetector(): Promise<void> {
    if (this.recuperando || this.cerrando) return;

    this.recuperando = true;
    this.reinicios++;
    console.warn('MediaPipe dejó de responder. Reiniciando el detector...');

    const anterior = this.hands;
    this.hands = null;
    this.isInitialized = false;
    this.envioEnCurso = null;
    this.huboResultado = false;
    this.calentado = false;

    try {
      Promise.resolve(anterior?.close()).catch(() => {});
    } catch {}

    try {
      await this.inicializarDetector();
    } catch (error) {
      console.warn('No se pudo reiniciar el detector:', error);
    } finally {
      this.recuperando = false;
    }
  }

  private dibujarFrame(): void {
    const ctx = this.canvasCtx;
    const canvas = this.canvasElement;
    const video = this.videoElement;

    if (!ctx || !canvas || !video || video.readyState < 2) return;
    if (video.currentTime === this.ultimoTiempoDibujado) return;
    this.ultimoTiempoDibujado = video.currentTime;

    try {
      ctx.save();
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

      const resultados = this.ultimosResultados;
      if (
        this.dibujarActivo &&
        resultados &&
        performance.now() - this.ultimoResultadoMs < this.VIGENCIA_RESULTADOS_MS
      ) {
        this.dibujarLandmarks(resultados);
      }

      ctx.restore();
    } catch (error) {
      console.warn('Error dibujando resultados:', error);
    }
  }

  private dibujarLandmarks(results: any): void {
    if (!this.canvasCtx) return;

    const drawConnectors = (window as any).drawConnectors;
    const drawLandmarks = (window as any).drawLandmarks;
    const handConnections = (window as any).HAND_CONNECTIONS;

    if ((!drawConnectors || !drawLandmarks || !handConnections) && !this.avisoDrawingUtilsMostrado) {
      console.warn('drawing_utils no disponible. Se usarán dibujos con canvas puro.');
      this.avisoDrawingUtilsMostrado = true;
    }

    if (!results.multiHandLandmarks || results.multiHandLandmarks.length === 0) return;

    for (let index = 0; index < results.multiHandLandmarks.length; index++) {
      const landmarks = results.multiHandLandmarks[index];
      const handedness = results.multiHandedness?.[index]?.label || 'Unknown';
      const score = results.multiHandedness?.[index]?.score ?? 0;

      const esConfiable = score >= this.umbralMano;
      const connectionColor = !esConfiable ? '#888888' : (handedness === 'Right' ? '#00FF00' : '#00FFFF');
      const landmarkColor = !esConfiable ? '#555555' : (handedness === 'Right' ? '#FF0000' : '#FF00FF');

      if (drawConnectors && drawLandmarks && handConnections) {
        drawConnectors(
          this.canvasCtx,
          landmarks,
          handConnections,
          { color: connectionColor, lineWidth: 2 }
        );
        drawLandmarks(
          this.canvasCtx,
          landmarks,
          { color: landmarkColor, fillColor: landmarkColor, lineWidth: 1, radius: 2 }
        );
      } else {
        this.dibujarPuntosCanvasPuro(landmarks, connectionColor, landmarkColor);
      }
    }
  }

  private dibujarPuntosCanvasPuro(landmarks: any[], connectionColor: string, landmarkColor: string): void {
    if (!this.canvasCtx) return;

    const canvas = this.canvasCtx.canvas;

    const conexiones: [number, number][] = [
      [0, 1], [1, 2], [2, 3], [3, 4],
      [0, 5], [5, 6], [6, 7], [7, 8],
      [5, 9], [9, 10], [10, 11], [11, 12],
      [9, 13], [13, 14], [14, 15], [15, 16],
      [13, 17], [17, 18], [18, 19], [19, 20],
      [0, 17]
    ];

    this.canvasCtx.strokeStyle = connectionColor;
    this.canvasCtx.lineWidth = 2;
    for (const [a, b] of conexiones) {
      const pa = landmarks[a];
      const pb = landmarks[b];
      if (!pa || !pb) continue;
      this.canvasCtx.beginPath();
      this.canvasCtx.moveTo(pa.x * canvas.width, pa.y * canvas.height);
      this.canvasCtx.lineTo(pb.x * canvas.width, pb.y * canvas.height);
      this.canvasCtx.stroke();
    }

    this.canvasCtx.fillStyle = landmarkColor;
    for (const p of landmarks) {
      this.canvasCtx.beginPath();
      this.canvasCtx.arc(p.x * canvas.width, p.y * canvas.height, 3, 0, 2 * Math.PI);
      this.canvasCtx.fill();
    }
  }

  async detenerDeteccion(): Promise<void> {
    if (this.cerrando) return;
    this.cerrando = true;
    this.isDetecting = false;

    if (this.animationFrameId !== null) {
      cancelAnimationFrame(this.animationFrameId);
      this.animationFrameId = null;
    }

    if (this.canvasCtx) {
      try {
        const canvas = this.canvasCtx.canvas;
        this.canvasCtx.clearRect(0, 0, canvas.width, canvas.height);
      } catch {}
    }

    if (this.envioEnCurso) {
      await Promise.race([
        this.envioEnCurso,
        new Promise(resolve => setTimeout(resolve, 300))
      ]);
    }

    this.canvasCtx = null;
    this.videoElement = null;
    this.canvasElement = null;
    this.onResultsCallback = null;
    this.ultimosResultados = null;
    this.ultimoResultadoMs = 0;
    this.ultimaManoMs = 0;
    this.ultimoTiempoVideo = -1;
    this.ultimoTiempoDibujado = -1;
    this.recuperando = false;
    this.intervaloMinimoEnvioMs = 0;
    this.ultimoEnvioMs = 0;
    this.cerrando = false;
  }

  verificarManoDetectada(results: any): boolean {
    if (!results?.multiHandLandmarks || results.multiHandLandmarks.length === 0) {
      return false;
    }

    const scores = results.multiHandedness?.map((h: any) => h.score ?? 0) ?? [];
    return scores.some((s: number) => s >= this.umbralMano);
  }

  evaluarEncuadre(results: any, requiereDosManos: boolean = false): EstadoEncuadre {
    const manos: any[][] = results?.multiHandLandmarks || [];
    if (manos.length === 0) return 'sin-mano';

    let cortada = false;
    let demasiadoGrande = false;

    for (const mano of manos) {
      let minX = Infinity;
      let maxX = -Infinity;
      let minY = Infinity;
      let maxY = -Infinity;

      for (const punto of mano) {
        if (punto.x < minX) minX = punto.x;
        if (punto.x > maxX) maxX = punto.x;
        if (punto.y < minY) minY = punto.y;
        if (punto.y > maxY) maxY = punto.y;
      }

      if (
        minX < this.MARGEN_BORDE ||
        maxX > 1 - this.MARGEN_BORDE ||
        minY < this.MARGEN_BORDE ||
        maxY > 1 - this.MARGEN_BORDE
      ) {
        cortada = true;
      }

      if (Math.max(maxX - minX, maxY - minY) > this.TAMANO_MAX_MANO) {
        demasiadoGrande = true;
      }
    }

    if (cortada || demasiadoGrande) return 'muy-cerca';
    if (requiereDosManos && manos.length < 2) return 'incompleto';
    return 'ok';
  }

  obtenerMensajeEncuadre(estado: EstadoEncuadre, requiereDosManos: boolean = false): string {
    switch (estado) {
      case 'muy-cerca':
        return 'Aleja un poco el celular: tu mano debe verse completa';
      case 'incompleto':
        return 'Se necesitan ambas manos dentro del encuadre';
      case 'sin-mano':
        return requiereDosManos
          ? 'No se ven tus manos: aleja el celular hasta ver tu torso y ambas manos'
          : 'No se ve tu mano: aleja el celular hasta ver tu torso y tu mano completa';
      default:
        return '';
    }
  }

  obtenerLandmarksConSlotsFijos(results: any): any[] {
    const lms = results?.multiHandLandmarks || [];
    const handedness = results?.multiHandedness || [];

    const slots: any[] = [[], []];

    for (let i = 0; i < lms.length; i++) {
      const label = (handedness[i]?.label || '').toString();
      let slot = label === 'Right' ? 0 : 1;
      if (slots[slot].length > 0 && slots[1 - slot].length === 0) {
        slot = 1 - slot;
      }
      if (slots[slot].length === 0) {
        slots[slot] = lms[i];
      }
    }

    return slots;
  }

  private obtenerTransformacionMarco(): { sx: number; sy: number; ox: number; oy: number } | null {
    if (!this.ASPECTO_REFERENCIA) return null;

    const aspecto = this.obtenerAspectoVideo();
    if (!aspecto) return null;

    const ref = this.ASPECTO_REFERENCIA;
    if (Math.abs(aspecto - ref) <= this.TOLERANCIA_ASPECTO) return null;

    if (aspecto > ref) {
      const sy = ref / aspecto;
      return { sx: 1, sy, ox: 0, oy: (1 - sy) / 2 };
    }

    const sx = aspecto / ref;
    return { sx, sy: 1, ox: (1 - sx) / 2, oy: 0 };
  }

  convertirSlotsASimplificados(slots: any[]): any[] {
    const t = this.obtenerTransformacionMarco();

    if (t && !this.avisoMarcoMostrado) {
      this.avisoMarcoMostrado = true;
      console.info(
        `[HandDetection] Video ${this.obtenerAspectoVideo().toFixed(3)}:1 → landmarks reubicados en marco ` +
        `${this.ASPECTO_REFERENCIA.toFixed(3)}:1`
      );
    }

    const manos = slots.map(mano => {
      const puntos = Array.isArray(mano) ? mano : [];
      return puntos.slice(0, 21).map((punto: any) => {
        const x = Number(punto.x) || 0;
        const y = Number(punto.y) || 0;
        const z = Number(punto.z) || 0;

        if (!t) return { x, y, z };

        return {
          x: t.ox + x * t.sx,
          y: t.oy + y * t.sy,
          z: z * t.sx
        };
      });
    });

    this.normalizarTamanoManos(manos);
    return manos;
  }

  private normalizarTamanoManos(manos: { x: number; y: number; z: number }[][]): void {
    const conPuntos = manos.filter(m => m.length >= 21);
    if (conPuntos.length === 0) {
      this.tamanoManoSuavizado = 0;
      return;
    }

    const aspecto = this.ASPECTO_REFERENCIA || this.obtenerAspectoVideo() || 1;

    let suma = 0;
    for (const m of conPuntos) {
      suma += Math.hypot((m[9].x - m[0].x) * aspecto, m[9].y - m[0].y);
    }
    const tamano = suma / conPuntos.length;

    this.tamanoManoSuavizado = this.tamanoManoSuavizado === 0
      ? tamano
      : this.tamanoManoSuavizado + this.SUAVIZADO_TAMANO * (tamano - this.tamanoManoSuavizado);

    if (this.LOG_TAMANO_MANO) {
      const ahora = performance.now();
      if (ahora - this.ultimoLogTamanoMs > 1500) {
        this.ultimoLogTamanoMs = ahora;
        console.info(`[HandDetection] tamaño de mano: ${this.tamanoManoSuavizado.toFixed(3)}`);
      }
    }

    if (!this.TAMANO_MANO_REFERENCIA || this.tamanoManoSuavizado <= 0) return;

    let factor = this.TAMANO_MANO_REFERENCIA / this.tamanoManoSuavizado;
    factor = Math.min(this.FACTOR_ESCALA_MAX, Math.max(this.FACTOR_ESCALA_MIN, factor));
    if (Math.abs(factor - 1) < this.ZONA_MUERTA_ESCALA) return;

    let cx = 0;
    let cy = 0;
    let n = 0;
    for (const m of conPuntos) {
      for (const p of m) {
        cx += p.x;
        cy += p.y;
        n++;
      }
    }
    cx /= n;
    cy /= n;

    for (const m of conPuntos) {
      for (const p of m) {
        p.x = cx + (p.x - cx) * factor;
        p.y = cy + (p.y - cy) * factor;
        p.z = p.z * factor;
      }
    }
  }

  calcularCentroMano(landmarks: any[]): { x: number, y: number } {
    if (!landmarks || landmarks.length === 0) {
      return { x: 0, y: 0 };
    }

    let sumX = 0;
    let sumY = 0;

    for (const landmark of landmarks) {
      sumX += landmark.x;
      sumY += landmark.y;
    }

    return { x: sumX / landmarks.length, y: sumY / landmarks.length };
  }
}