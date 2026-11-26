import { Injectable, NgZone } from '@angular/core';

interface Punto {
  x: number;
  y: number;
}

interface Mascara {
  puntos: Punto[];
  ancho: number;
  alto: number;
}

@Injectable({
  providedIn: 'root'
})
export class PrivacyFilterService {
  private canvas: HTMLCanvasElement = document.createElement('canvas');
  private ctx: CanvasRenderingContext2D = this.canvas.getContext('2d', { alpha: false })!;

  private canvasMascara: HTMLCanvasElement = document.createElement('canvas');
  private ctxMascara: CanvasRenderingContext2D = this.canvasMascara.getContext('2d')!;
  private mascaraSucia = true;

  private historial: Mascara[][] = [];
  private video: HTMLVideoElement | null = null;
  private renderFrameId: number | null = null;
  private idRender = 0;
  private resultadosSinMano = 0;
  private ultimoTiempoVideo = -1;

  private readonly RESULTADOS_EN_HISTORIAL = 4;
  private readonly RESULTADOS_SIN_MANO_TOLERADOS = 8;
  private readonly MARGEN = 0.25;
  private readonly MARGEN_MINIMO_PX = 16;
  private readonly ESCALA_MASCARA = 0.5;

  constructor(private ngZone: NgZone) {}

  actualizarMascara(results: any): void {
    const manos: any[][] = results?.multiHandLandmarks ?? [];

    const mascaras: Mascara[] = manos.map(landmarks => {
      const pts: Punto[] = landmarks.map((p: any) => ({ x: p.x, y: p.y }));
      const puntos = this.envolventeConvexa(pts);
      const xs = puntos.map(p => p.x);
      const ys = puntos.map(p => p.y);

      return {
        puntos,
        ancho: Math.max(...xs) - Math.min(...xs),
        alto: Math.max(...ys) - Math.min(...ys)
      };
    });

    if (mascaras.length === 0) {
      this.resultadosSinMano++;
      if (this.resultadosSinMano > this.RESULTADOS_SIN_MANO_TOLERADOS && this.historial.length > 0) {
        this.historial = [];
        this.mascaraSucia = true;
      }
      return;
    }

    this.resultadosSinMano = 0;
    this.historial.push(mascaras);
    if (this.historial.length > this.RESULTADOS_EN_HISTORIAL) {
      this.historial.shift();
    }
    this.mascaraSucia = true;
  }

  iniciarRender(video: HTMLVideoElement): void {
    this.detenerRender();
    this.video = video;
    this.ultimoTiempoVideo = -1;
    this.mascaraSucia = true;
    const id = ++this.idRender;

    const bucle = () => {
      if (!this.video || id !== this.idRender) return;

      const actual = this.video.currentTime;
      if (actual !== this.ultimoTiempoVideo || this.mascaraSucia) {
        this.ultimoTiempoVideo = actual;
        this.dibujar();
      }

      this.renderFrameId = requestAnimationFrame(bucle);
    };

    this.dibujar();

    this.ngZone.runOutsideAngular(() => {
      this.renderFrameId = requestAnimationFrame(bucle);
    });
  }

  detenerRender(): void {
    this.idRender++;

    if (this.renderFrameId !== null) {
      cancelAnimationFrame(this.renderFrameId);
      this.renderFrameId = null;
    }

    this.video = null;
  }

  obtenerStream(fps: number = 30): MediaStream {
    return this.canvas.captureStream(fps);
  }

  reiniciar(): void {
    this.historial = [];
    this.resultadosSinMano = 0;
    this.mascaraSucia = true;
  }

  private dibujar(): void {
    const video = this.video;
    if (!video || video.readyState < 2) return;

    const w = video.videoWidth;
    const h = video.videoHeight;
    if (!w || !h) return;

    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }

    const mw = Math.max(1, Math.round(w * this.ESCALA_MASCARA));
    const mh = Math.max(1, Math.round(h * this.ESCALA_MASCARA));

    if (this.canvasMascara.width !== mw || this.canvasMascara.height !== mh) {
      this.canvasMascara.width = mw;
      this.canvasMascara.height = mh;
      this.mascaraSucia = true;
    }

    if (this.mascaraSucia) {
      this.pintarMascara(mw, mh);
      this.mascaraSucia = false;
    }

    const ctx = this.ctx;
    ctx.globalCompositeOperation = 'source-over';
    ctx.drawImage(video, 0, 0, w, h);
    ctx.drawImage(this.canvasMascara, 0, 0, w, h);
  }

  private pintarMascara(mw: number, mh: number): void {
    const m = this.ctxMascara;

    m.globalCompositeOperation = 'source-over';
    m.clearRect(0, 0, mw, mh);
    m.fillStyle = '#000';
    m.fillRect(0, 0, mw, mh);

    m.globalCompositeOperation = 'destination-out';
    m.fillStyle = '#fff';
    m.strokeStyle = '#fff';
    m.lineJoin = 'round';

    for (const mascaras of this.historial) {
      for (const mascara of mascaras) {
        const tam = Math.max(mascara.ancho * mw, mascara.alto * mh);
        const pad = Math.max(this.MARGEN_MINIMO_PX * this.ESCALA_MASCARA, tam * this.MARGEN);

        m.beginPath();
        mascara.puntos.forEach((p, i) =>
          i === 0 ? m.moveTo(p.x * mw, p.y * mh) : m.lineTo(p.x * mw, p.y * mh)
        );
        m.closePath();
        m.lineWidth = pad * 2;
        m.fill();
        m.stroke();
      }
    }

    m.globalCompositeOperation = 'source-over';
  }

  private envolventeConvexa(puntos: Punto[]): Punto[] {
    const p = [...puntos].sort((a, b) => a.x - b.x || a.y - b.y);
    if (p.length < 3) return p;

    const cruz = (o: Punto, a: Punto, b: Punto) =>
      (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);

    const inferior: Punto[] = [];
    for (const q of p) {
      while (inferior.length >= 2 && cruz(inferior[inferior.length - 2], inferior[inferior.length - 1], q) <= 0) {
        inferior.pop();
      }
      inferior.push(q);
    }

    const superior: Punto[] = [];
    for (const q of [...p].reverse()) {
      while (superior.length >= 2 && cruz(superior[superior.length - 2], superior[superior.length - 1], q) <= 0) {
        superior.pop();
      }
      superior.push(q);
    }

    inferior.pop();
    superior.pop();
    return inferior.concat(superior);
  }
}