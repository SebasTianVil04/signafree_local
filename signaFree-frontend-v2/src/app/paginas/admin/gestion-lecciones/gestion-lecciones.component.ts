import { ChangeDetectorRef, Component, NgZone, OnInit, effect, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { injectQuery, injectQueryClient } from '@tanstack/angular-query-experimental';
import { firstValueFrom } from 'rxjs';
import { LeccionesService } from '../../../servicios/lecciones.service';
import { Leccion, CategoriaDB } from '../../../modelos/leccion.model';
import { AlertasService } from '../../../servicios/alertas.service';

const QK_CATEGORIAS = ['categoriasLecciones'] as const;
/** Prefijo de la lista paginada de la tabla (la clave completa incluye la consulta). */
const QK_LECCIONES = ['lecciones'] as const;
/** Lista completa, usada solo por el selector de lección previa. */
const QK_LECCIONES_TODAS = ['leccionesTodas'] as const;

const STALE_CATEGORIAS = 5 * 60 * 1000;
const STALE_LECCIONES = 30 * 1000;

interface ConsultaLecciones {
  pagina: number;
  porPagina: number;
  busqueda: string;
  categoriaId?: number;
  nivel?: number;
}

@Component({
  selector: 'app-gestion-lecciones',
  templateUrl: './gestion-lecciones.component.html',
  styleUrls: ['./gestion-lecciones.component.scss'],
  standalone: false
})
export class GestionLeccionesComponent implements OnInit {
  private readonly alertas = inject(AlertasService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly ngZone = inject(NgZone);
  lecciones: Leccion[] = [];
  leccionesFiltradas: Leccion[] = [];
  todasLasLecciones: Leccion[] = [];
  categorias: CategoriaDB[] = [];
  leccionesParaSelect: Leccion[] = [];

  pagina = 1;
  porPagina = 10;
  total = 0;
  totalPaginas = 1;

  error: string | null = null;
  mostrarModal = false;
  modoEdicion = false;

  filtros = {
    busqueda: '',
    categoria_id: undefined as number | undefined,
    nivel: undefined as number | undefined
  };

  formulario: any = {
    categoria_id: null,
    titulo: '',
    descripcion: '',
    sena: '',
    nivel_dificultad: 1,
    orden: 1,
    leccion_previa_id: null,
    puntos_base: 10,
    puntos_perfecto: 20,
    activa: true,
    bloqueada: false
  };

  private readonly consulta = signal<ConsultaLecciones>({
    pagina: 1,
    porPagina: 10,
    busqueda: '',
    categoriaId: undefined,
    nivel: undefined
  });

  private queryClient = injectQueryClient();

  private categoriasQuery = injectQuery(() => ({
    queryKey: QK_CATEGORIAS,
    queryFn: () => firstValueFrom(this.leccionesService.obtenerCategorias(true)),
    staleTime: STALE_CATEGORIAS
  }));

  private leccionesQuery = injectQuery(() => {
    const consulta = this.consulta();
    return {
      queryKey: [...QK_LECCIONES, consulta],
      queryFn: () => firstValueFrom(this.leccionesService.obtenerLecciones({
        categoria: consulta.categoriaId,
        busqueda: consulta.busqueda,
        nivel: consulta.nivel,
        pagina: consulta.pagina,
        por_pagina: consulta.porPagina
      })),
      staleTime: STALE_LECCIONES
    };
  });

  private todasLeccionesQuery = injectQuery(() => ({
    queryKey: QK_LECCIONES_TODAS,
    queryFn: () => firstValueFrom(this.leccionesService.obtenerLecciones()),
    staleTime: STALE_LECCIONES
  }));

  constructor(
    private leccionesService: LeccionesService,
    private router: Router
  ) {
    effect(() => {
      const respuesta = this.categoriasQuery.data();
      if (respuesta?.exito && respuesta.datos) {
        this.categorias = respuesta.datos;
        this.refrescarVista();
      }
    });

    effect(() => {
      if (this.categoriasQuery.isError()) {
        console.error('Error cargando categorías:', this.categoriasQuery.error());
        this.error = 'No se pudieron cargar las categorías';
        this.refrescarVista();
      }
    });

    effect(() => {
      const respuesta = this.leccionesQuery.data();
      if (respuesta?.exito && respuesta.datos) {
        this.lecciones = respuesta.datos;
        this.leccionesFiltradas = respuesta.datos;
        this.pagina = respuesta.pagina;
        this.porPagina = respuesta.por_pagina;
        this.total = respuesta.total;
        this.totalPaginas = respuesta.total_paginas;
        this.refrescarVista();
      }
    });

    effect(() => {
      const respuesta = this.todasLeccionesQuery.data();
      if (respuesta?.exito && respuesta.datos) {
        this.todasLasLecciones = respuesta.datos;
        this.prepararLeccionesParaSelect();
        this.refrescarVista();
      }
    });

    effect(() => {
      if (this.leccionesQuery.isError()) {
        console.error('Error cargando lecciones:', this.leccionesQuery.error());
        this.error = 'Error al cargar las lecciones';
        this.refrescarVista();
      }
    });
  }

  get cargando(): boolean {
    return this.categoriasQuery.isPending() || this.leccionesQuery.isPending();
  }

  ngOnInit(): void {
  }

  cargarCategorias(): void {
    this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS });
  }

  cargarLecciones(): void {
    this.error = null;
    this.invalidarLecciones();
  }

  private invalidarLecciones(): void {
    this.queryClient.invalidateQueries({ queryKey: QK_LECCIONES });
    this.queryClient.invalidateQueries({ queryKey: QK_LECCIONES_TODAS });
  }

  prepararLeccionesParaSelect(): void {
    this.leccionesParaSelect = this.todasLasLecciones
      .filter(l => l.activa)
      .sort((a, b) => a.orden - b.orden);
  }

  /** Los filtros se aplican en el servidor: cualquier cambio vuelve a la página 1. */
  aplicarFiltros(): void {
    this.pagina = 1;
    this.consulta.update(c => ({
      ...c,
      pagina: 1,
      busqueda: this.filtros.busqueda ?? '',
      categoriaId: this.filtros.categoria_id,
      nivel: this.filtros.nivel
    }));
  }

  cambiarPagina(pagina: number): void {
    this.pagina = pagina;
    this.consulta.update(c => ({ ...c, pagina }));
  }

  cambiarPorPagina(porPagina: number): void {
    this.porPagina = porPagina;
    this.pagina = 1;
    this.consulta.update(c => ({ ...c, porPagina, pagina: 1 }));
  }

  limpiarFiltros(): void {
    this.filtros = {
      busqueda: '',
      categoria_id: undefined,
      nivel: undefined
    };
    this.aplicarFiltros();
  }

  abrirModalNuevo(): void {
    this.modoEdicion = false;
    this.formulario = {
      categoria_id: null,
      titulo: '',
      descripcion: '',
      sena: '',
      nivel_dificultad: 1,
      orden: this.todasLasLecciones.length + 1,
      leccion_previa_id: null,
      puntos_base: 10,
      puntos_perfecto: 20,
      activa: true,
      bloqueada: false
    };
    this.error = null;
    this.mostrarModal = true;
  }

  editarLeccion(leccion: Leccion): void {
    this.modoEdicion = true;
    this.formulario = { ...leccion };
    this.error = null;
    this.mostrarModal = true;
  }

  cerrarModal(): void {
    this.mostrarModal = false;
    this.error = null;
  }

  guardarLeccion(): void {
    if (!this.validarFormulario()) {
      return;
    }

    this.error = null;

    if (this.modoEdicion) {
      this.leccionesService.actualizarLeccion(this.formulario.id, this.formulario).subscribe({
        next: (response) => {
          if (response.exito) {
            this.alertas.exito('Lección actualizada exitosamente');
            this.invalidarLecciones();
            this.cerrarModal();
          } else {
            this.error = response.mensaje || 'Error al actualizar la lección';
          }
        },
        error: (err) => {
          this.error = 'Error al actualizar la lección';
          console.error(err);
        }
      });
    } else {
      this.leccionesService.crearLeccion(this.formulario).subscribe({
        next: (response) => {
          if (response.exito) {
            this.alertas.exito('Lección creada exitosamente');
            this.invalidarLecciones();
            this.cerrarModal();
          } else {
            this.error = response.mensaje || 'Error al crear la lección';
          }
        },
        error: (err) => {
          this.error = 'Error al crear la lección';
          console.error(err);
        }
      });
    }
  }

  validarFormulario(): boolean {
    if (!this.formulario.categoria_id) {
      this.error = 'Debes seleccionar una categoría';
      return false;
    }
    if (!this.formulario.titulo || this.formulario.titulo.trim() === '') {
      this.error = 'El título es requerido';
      return false;
    }
    if (!this.formulario.sena || this.formulario.sena.trim() === '') {
      this.error = 'La seña es requerida';
      return false;
    }
    if (!this.formulario.nivel_dificultad) {
      this.error = 'El nivel de dificultad es requerido';
      return false;
    }
    if (!this.formulario.orden || this.formulario.orden < 1) {
      this.error = 'El orden debe ser mayor a 0';
      return false;
    }
    if (!this.formulario.puntos_base || this.formulario.puntos_base < 1) {
      this.error = 'Los puntos base deben ser mayores a 0';
      return false;
    }
    if (!this.formulario.puntos_perfecto || this.formulario.puntos_perfecto < 1) {
      this.error = 'Los puntos perfectos deben ser mayores a 0';
      return false;
    }
    return true;
  }

  gestionarClases(leccion: Leccion): void {
    if (!leccion.id) {
      console.error('Lección sin ID');
      return;
    }
    this.router.navigate(['/admin/lecciones', leccion.id, 'clases']);
  }

  toggleLeccion(leccion: Leccion): void {
    if (!leccion.id) {
      console.error('Lección sin ID');
      return;
    }

    const nuevoEstado = {
      activa: !leccion.activa || leccion.bloqueada ? true : false,
      bloqueada: leccion.bloqueada ? false : leccion.bloqueada
    };

    const accion = nuevoEstado.activa ? 'activar' : 'desactivar';

    this.leccionesService.actualizarLeccion(leccion.id, nuevoEstado).subscribe({
      next: (response) => {
        if (response.exito) {
          this.alertas.exito(`Lección ${accion}ada exitosamente`);
          this.invalidarLecciones();
        } else {
          this.alertas.error(`Error al ${accion} la lección`);
        }
      },
      error: (err) => {
        this.alertas.error(`Error al ${accion} la lección`);
        console.error(err);
      }
    });
  }

  async confirmarEliminar(leccion: Leccion): Promise<void> {
    if (await this.alertas.confirmar({ titulo: `¿Estás seguro de que deseas eliminar la lección "${leccion.titulo}"? Esta acción no se puede deshacer.`, peligro: true })) {
      this.eliminarLeccion(leccion.id);
    }
  }

  eliminarLeccion(leccionId: number): void {
    this.error = null;

    this.leccionesService.eliminarLeccion(leccionId).subscribe({
      next: (response) => {
        if (response.exito) {
          this.alertas.exito('Lección eliminada exitosamente');
          this.invalidarLecciones();
        } else {
          this.alertas.error(response.mensaje || 'Error al eliminar la lección');
        }
      },
      error: (err) => {
        this.alertas.error('Error al eliminar la lección');
        console.error(err);
      }
    });
  }

  obtenerClaseNivel(nivel: number): string {
    const mapeo: Record<number, string> = {
      1: 'bg-nivel-principiante',
      2: 'bg-nivel-intermedio',
      3: 'bg-nivel-avanzado'
    };
    return mapeo[nivel] || 'bg-secondary';
  }

  obtenerEtiquetaNivel(nivel: number): string {
    const mapeo: Record<number, string> = {
      1: 'Principiante',
      2: 'Intermedio',
      3: 'Avanzado'
    };
    return mapeo[nivel] || 'Desconocido';
  }

  obtenerNombreCategoria(categoriaId: number): string {
    const categoria = this.categorias.find(c => c.id === categoriaId);
    return categoria?.nombre || 'Sin categoría';
  }

  private refrescarVista(): void {
    this.ngZone.run(() => this.cdr.markForCheck());
  }
}
