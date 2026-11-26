import { Component, OnInit, OnDestroy, ViewChild, NgZone } from '@angular/core';

const CATEGORIA_ALFABETO_ID = 6;

@Component({
  selector: 'app-deletreo',
  templateUrl: './deletreo.component.html',
  styleUrls: ['./deletreo.component.scss'],
  standalone: false,
})
export class DeletreoComponent implements OnInit, OnDestroy {
  @ViewChild('camara') camara?: { reanudar(): void };

  nombreObjetivo = '';
  modoGuiado = false;
  letrasObjetivo: string[] = [];
  letraActualIndex = 0;
  completado = false;

  readonly categoriaId: number = CATEGORIA_ALFABETO_ID;
  precisionMinima = 0.8;

  practicaEnCurso = false;
  mostrarRespuesta = false;
  respuestaCorrecta = false;
  ultimaPrecision = 0;
  ultimaSenaDetectada = '';
  mensajeFeedback = '';
  avisoSiguiente = '';
  aciertos = 0;
  intentos = 0;

  error: string | null = null;

  readonly vozDisponible: boolean = typeof window !== 'undefined' && 'speechSynthesis' in window;
  hablando = false;

  private timerAviso: any = null;
  private timerVoz: any = null;
  private destruido = false;

  constructor(private ngZone: NgZone) {}

  ngOnInit(): void {
    if (this.vozDisponible) {
      window.speechSynthesis.getVoices();
    }
  }

  ngOnDestroy(): void {
    this.destruido = true;
    this.limpiarAviso();
    this.detenerVoz();
  }

  get letraActual(): string {
    return this.letrasObjetivo[this.letraActualIndex] || '';
  }

  rutaImagen(letra: string): string {
    return `assets/lsp/${letra.toLowerCase()}.png`;
  }

  iniciarPractica(): void {
    const letras = this.nombreObjetivo
      .toUpperCase()
      .split('')
      .filter((l) => /^[A-ZÑ]$/.test(l));

    if (letras.length === 0) {
      this.error = 'Escribe un nombre con letras válidas.';
      return;
    }

    this.error = null;
    this.letrasObjetivo = letras;
    this.modoGuiado = true;
    this.reiniciarEstado();
  }

  iniciarCamara(): void {
    this.limpiarRespuesta();
    this.limpiarAviso();
    this.practicaEnCurso = true;
  }

  procesarResultado(resultado: any): void {
    if (resultado?.mensaje === 'Cancelado') {
      this.practicaEnCurso = false;
      this.limpiarRespuesta();
      this.limpiarAviso();
      return;
    }

    this.intentos++;

    const detectada = (resultado?.sena_reconocida ?? '').toString().trim().toUpperCase();
    const esperada = this.letraActual.trim().toUpperCase();

    let precision = Number(resultado?.precision);
    if (isNaN(precision)) precision = 0;
    if (precision > 1) precision = precision / 100;

    const coincide = detectada !== '' && detectada === esperada;
    const suficiente = precision >= this.precisionMinima;

    this.ultimaSenaDetectada = detectada;
    this.ultimaPrecision = coincide ? precision : 0;
    this.respuestaCorrecta = coincide && suficiente;

    if (this.respuestaCorrecta) {
      this.aciertos++;
      this.mostrarRespuesta = false;
      this.letraActualIndex++;

      if (this.letraActualIndex >= this.letrasObjetivo.length) {
        this.completado = true;
        this.practicaEnCurso = false;
        this.limpiarAviso();
        this.programarVoz();
        return;
      }

      this.mostrarAviso(
        `¡Correcto! Grabando siguiente letra: ${this.letraActual} (${this.letraActualIndex + 1} de ${this.letrasObjetivo.length})`
      );
      this.reanudarCamara();
      return;
    }

    this.mostrarRespuesta = true;

    if (!coincide) {
      this.mensajeFeedback =
        `La seña detectada "${detectada || '—'}" no coincide con la letra "${esperada}".`;
    } else {
      this.mensajeFeedback =
        `Letra correcta, pero la precisión fue ${(precision * 100).toFixed(1)}%. ` +
        `Se requiere al menos ${(this.precisionMinima * 100).toFixed(0)}%.`;
    }
  }

  reintentar(): void {
    this.limpiarRespuesta();
    this.limpiarAviso();
    this.reanudarCamara();
  }

  reiniciarPractica(): void {
    this.reiniciarEstado();
  }

  salirModoGuiado(): void {
    this.modoGuiado = false;
    this.letrasObjetivo = [];
    this.reiniciarEstado();
  }

  hablarNombre(): void {
    const nombre = this.nombreObjetivo.trim();
    if (!this.vozDisponible || !nombre) return;

    const synth = window.speechSynthesis;
    synth.cancel();

    const utterance = new SpeechSynthesisUtterance(nombre.toLowerCase());
    const voz = this.elegirVozEspanol(synth.getVoices());

    utterance.lang = voz?.lang || 'es-PE';
    if (voz) utterance.voice = voz;
    utterance.rate = 0.85;
    utterance.pitch = 1;
    utterance.volume = 1;

    utterance.onstart = () => this.ngZone.run(() => (this.hablando = true));
    utterance.onend = () => this.ngZone.run(() => (this.hablando = false));
    utterance.onerror = () => this.ngZone.run(() => (this.hablando = false));

    synth.speak(utterance);
  }

  private reanudarCamara(): void {
    setTimeout(() => {
      if (!this.destruido) this.camara?.reanudar();
    }, 0);
  }

  private elegirVozEspanol(voces: SpeechSynthesisVoice[]): SpeechSynthesisVoice | undefined {
    const normalizar = (v: SpeechSynthesisVoice) => v.lang.replace('_', '-');
    const preferidas = ['es-PE', 'es-MX', 'es-US', 'es-419', 'es-ES'];

    for (const codigo of preferidas) {
      const encontrada = voces.find((v) => normalizar(v) === codigo);
      if (encontrada) return encontrada;
    }

    return voces.find((v) => normalizar(v).toLowerCase().startsWith('es'));
  }

  private programarVoz(): void {
    if (!this.vozDisponible) return;
    if (this.timerVoz) clearTimeout(this.timerVoz);
    this.timerVoz = setTimeout(() => {
      this.timerVoz = null;
      this.hablarNombre();
    }, 500);
  }

  private detenerVoz(): void {
    if (this.timerVoz) {
      clearTimeout(this.timerVoz);
      this.timerVoz = null;
    }
    if (this.vozDisponible) {
      window.speechSynthesis.cancel();
    }
    this.hablando = false;
  }

  private mostrarAviso(mensaje: string): void {
    this.limpiarAviso();
    this.avisoSiguiente = mensaje;
    this.timerAviso = setTimeout(() => {
      this.avisoSiguiente = '';
      this.timerAviso = null;
    }, 3500);
  }

  private limpiarAviso(): void {
    if (this.timerAviso) {
      clearTimeout(this.timerAviso);
      this.timerAviso = null;
    }
    this.avisoSiguiente = '';
  }

  private limpiarRespuesta(): void {
    this.mostrarRespuesta = false;
    this.ultimaPrecision = 0;
    this.ultimaSenaDetectada = '';
    this.respuestaCorrecta = false;
    this.mensajeFeedback = '';
  }

  private reiniciarEstado(): void {
    this.detenerVoz();
    this.letraActualIndex = 0;
    this.completado = false;
    this.aciertos = 0;
    this.intentos = 0;
    this.practicaEnCurso = false;
    this.limpiarRespuesta();
    this.limpiarAviso();
  }
}