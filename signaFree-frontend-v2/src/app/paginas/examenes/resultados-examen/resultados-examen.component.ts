// src/app/paginas/examenes/resultados-examen/resultados-examen.component.ts
import { ChangeDetectorRef, Component, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { forkJoin, Observable, of } from 'rxjs';
import { catchError, finalize, timeout } from 'rxjs/operators';
import { ExamenService } from '../../../servicios/examen.service';

interface ResultadoExamenDetalle {
  id?: number;
  puntuacion_obtenida: number;
  puntuacion_maxima: number;
  porcentaje: number;
  aprobado: boolean;
  tiempo_empleado: number;
  fecha_finalizacion: string;
  respuestas_correctas: number;
  total_preguntas: number;
}

const TIEMPO_MAXIMO_PETICION_MS = 15000;

@Component({
  selector: 'app-resultados-examen',
  templateUrl: './resultados-examen.component.html',
  styleUrls: ['./resultados-examen.component.scss'],
  standalone: false
})
export class ResultadosExamenComponent implements OnInit {
  examen: any = null;
  resultados: ResultadoExamenDetalle[] = [];
  resultadoActual: any = null;
  cargando = true;
  error: string | null = null;
  examenId: number;

  mejorResultado: ResultadoExamenDetalle | null = null;
  promedioPorcentaje = 0;
  totalIntentos = 0;
  aprobados = 0;

  constructor(
    private route: ActivatedRoute,
    private router: Router,
    private examenService: ExamenService,
    private cdr: ChangeDetectorRef
  ) {
    const idParam = this.route.snapshot.params['id'];
    const idParseado = parseInt(idParam, 10);
    this.examenId = isNaN(idParseado) ? 0 : idParseado;
  }

  ngOnInit(): void {
    const navigation = this.router.getCurrentNavigation();
    if (navigation?.extras?.state?.['resultado']) {
      this.resultadoActual = navigation.extras.state['resultado'];
    }

    if (!this.examenId) {
      this.error = 'ID de examen inválido';
      this.cargando = false;
      return;
    }

    this.cargarDatos();
  }

  reintentarCarga(): void {
    this.cargarDatos();
  }

  /**
   * Carga examen y resultados en paralelo. El spinner se apaga siempre (finalize),
   * incluso si una petición falla o tarda demasiado, y se marca la vista para revisión.
   */
  private cargarDatos(): void {
    this.cargando = true;
    this.error = null;
    this.cdr.markForCheck();

    forkJoin({
      examen: this.peticionSegura(this.examenService.obtenerExamen(this.examenId), 'examen'),
      resultados: this.peticionSegura(this.examenService.obtenerResultadosExamen(this.examenId), 'resultados')
    })
      .pipe(
        finalize(() => {
          this.cargando = false;
          this.cdr.markForCheck();
        })
      )
      .subscribe(({ examen, resultados }) => {
        this.examen = examen?.datos ?? null;

        if (resultados === null) {
          this.resultados = [];
          this.error = 'No se pudieron cargar los resultados. Intenta nuevamente.';
        } else {
          this.resultados = this.normalizarResultados(resultados?.datos);
        }

        this.calcularEstadisticas();
        this.cdr.markForCheck();
      });
  }

  private peticionSegura<T>(peticion: Observable<T>, nombre: string): Observable<T | null> {
    return peticion.pipe(
      timeout({ first: TIEMPO_MAXIMO_PETICION_MS }),
      catchError(error => {
        console.error(`Error cargando ${nombre}:`, error);
        return of(null);
      })
    );
  }

  private normalizarResultados(datos: unknown): ResultadoExamenDetalle[] {
    if (!Array.isArray(datos)) {
      return [];
    }

    return datos.map((resultado: any) => ({
      id: resultado.id,
      puntuacion_obtenida: Number(resultado.puntuacion_obtenida) || 0,
      puntuacion_maxima: Number(resultado.puntuacion_maxima) || 0,
      porcentaje: Number(resultado.porcentaje) || 0,
      aprobado: !!resultado.aprobado,
      tiempo_empleado: Number(resultado.tiempo_empleado) || 0,
      fecha_finalizacion: resultado.fecha_finalizacion,
      respuestas_correctas: Number(resultado.respuestas_correctas) || 0,
      total_preguntas: Number(resultado.total_preguntas) || 0
    }));
  }

  calcularEstadisticas() {
    if (!this.resultados || this.resultados.length === 0) {
      this.mejorResultado = null;
      this.promedioPorcentaje = 0;
      this.totalIntentos = 0;
      this.aprobados = 0;
      return;
    }

    this.totalIntentos = this.resultados.length;
    this.aprobados = this.resultados.filter(r => r.aprobado).length;
    this.promedioPorcentaje = this.resultados.reduce((sum, r) => sum + r.porcentaje, 0) / this.totalIntentos;
    this.mejorResultado = this.resultados.reduce((best, current) =>
      current.porcentaje > best.porcentaje ? current : best
    );
  }

  tomarExamenNuevamente() {
    this.router.navigate(['/examenes', this.examenId, 'tomar']);
  }

  volverALista() {
    this.router.navigate(['/examenes']);
  }

  formatTiempo(segundos: number): string {
    if (!segundos) return '--:--';
    const minutos = Math.floor(segundos / 60);
    const segs = segundos % 60;
    return `${minutos}:${segs.toString().padStart(2, '0')}`;
  }

  getNivelTexto(): string {
    return this.examen?.tipo === 'final' ? 'Final' : `Nivel ${this.examen?.nivel}`;
  }
}
