import { Component, OnDestroy, OnInit, inject, ChangeDetectorRef, NgZone } from '@angular/core';
import { HttpErrorResponse, HttpEventType } from '@angular/common/http';
import { ActivatedRoute, Router } from '@angular/router';
import { LeccionesService } from '../../../servicios/lecciones.service';
import { Clase, ClaseActualizar, ClaseCrear, ClasesService } from '../../../servicios/clase.service';
import { AlertasService } from '../../../servicios/alertas.service';
import { Subscription } from 'rxjs';

const EXTENSIONES_VIDEO_PERMITIDAS = ['mp4', 'webm'];
const TAMANO_MAXIMO_VIDEO = 300 * 1024 * 1024;

@Component({
  selector: 'app-gestion-clases',
  templateUrl: './gestion-clases.component.html',
  styleUrls: ['./gestion-clases.component.scss'],
  standalone: false
})
export class GestionClasesComponent implements OnInit, OnDestroy {
  private readonly ngZone = inject(NgZone);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly alertas = inject(AlertasService);
  leccionId!: number;
  leccion: any = null;
  clases: Clase[] = [];
  clasesFiltradas: Clase[] = [];
  cargando = false;
  error: string = '';

  pagina = 1;
  porPagina = 10;
  total = 0;
  totalPaginas = 1;
  private suscripcionClases?: Subscription;

  mostrarModal = false;
  modoEdicion = false;
  claseSeleccionada: Clase | null = null;

  guardando = false;
  archivoVideo: File | null = null;
  subiendoVideo = false;
  progresoSubida = 0;
  eliminandoVideo = false;

  filtros = {
    busqueda: '',
    activa: undefined as boolean | undefined
  };

  formulario: ClaseCrear = {
    leccion_id: 0,
    titulo: '',
    descripcion: '',
    contenido_texto: '',
    sena: '',
    tipo_video: 'youtube',
    video_url: '',
    video_id: '',
    imagen_referencia: '',
    gif_demostracion: '',
    orden: 1,
    duracion_estimada: 10,
    tips: '',
    errores_comunes: '',
    requiere_practica: true,
    intentos_minimos: 3,
    precision_minima: 0.7,
    activa: true
  };

  tiposVideo = [
    { valor: 'youtube', etiqueta: 'YouTube' },
    { valor: 'google_drive', etiqueta: 'Google Drive' },
    { valor: 'vimeo', etiqueta: 'Vimeo' }
  ];

  constructor(
    private route: ActivatedRoute,
    private router: Router,
    private clasesService: ClasesService,
    private leccionesService: LeccionesService
  ) { }

  ngOnInit(): void {
    this.route.params.subscribe(params => {
      this.leccionId = +params['leccionId'];
      if (this.leccionId) {
        this.formulario.leccion_id = this.leccionId;
        this.pagina = 1;
        this.cargarLeccion();
        this.cargarClases();
      }
    });
  }

  ngOnDestroy(): void {
    this.suscripcionClases?.unsubscribe();
  }

  cargarLeccion(): void {
    this.leccionesService.obtenerLeccion(this.leccionId).subscribe({
      next: (response) => {
          this.refrescarVista();
        if (response.exito && response.datos) {
          this.leccion = response.datos;
        }
      },
      error: (err) => {
          this.refrescarVista();
        console.error('Error al cargar lección:', err);
        this.error = 'No se pudo cargar la información de la lección';
      }
    });
  }

  cargarClases(): void {
    this.cargando = true;
    this.error = '';

    // Cada carga reemplaza a la anterior para que una respuesta lenta no pise a una más reciente.
    this.suscripcionClases?.unsubscribe();
    this.suscripcionClases = this.clasesService.obtenerClasesDeLeccion(this.leccionId, {
      busqueda: this.filtros.busqueda,
      activa: this.filtros.activa,
      pagina: this.pagina,
      por_pagina: this.porPagina
    }).subscribe({
      next: (response) => {
          this.refrescarVista();
        this.cargando = false;
        if (response.exito && response.datos) {
          this.clases = response.datos;
          this.clasesFiltradas = response.datos;
          this.pagina = response.pagina;
          this.porPagina = response.por_pagina;
          this.total = response.total;
          this.totalPaginas = response.total_paginas ?? 1;
        } else {
          this.error = response.mensaje || 'Error al cargar clases';
          this.limpiarListado();
        }
      },
      error: (err) => {
          this.refrescarVista();
        this.cargando = false;
        this.error = err.error?.detail || err.error?.mensaje || 'Error al cargar clases';
        this.limpiarListado();
        console.error('Error:', err);
      }
    });
  }

  private limpiarListado(): void {
    this.clases = [];
    this.clasesFiltradas = [];
    this.total = 0;
    this.totalPaginas = 1;
  }

  /** Los filtros se aplican en el servidor: cualquier cambio vuelve a la página 1. */
  aplicarFiltros(): void {
    this.pagina = 1;
    this.cargarClases();
  }

  cambiarPagina(pagina: number): void {
    this.pagina = pagina;
    this.cargarClases();
  }

  cambiarPorPagina(porPagina: number): void {
    this.porPagina = porPagina;
    this.pagina = 1;
    this.cargarClases();
  }

  limpiarFiltros(): void {
    this.filtros = {
      busqueda: '',
      activa: undefined
    };
    this.aplicarFiltros();
  }

  abrirModalNueva(): void {
    this.modoEdicion = false;
    this.claseSeleccionada = null;
    this.resetearFormulario();
    this.mostrarModal = true;
  }

  abrirModalEditar(clase: Clase): void {
    this.modoEdicion = true;
    this.claseSeleccionada = clase;
    this.cargarDatosFormulario(clase);
    this.mostrarModal = true;
  }

  cerrarModal(): void {
    if (this.subiendoVideo) {
      return;
    }
    this.mostrarModal = false;
    this.resetearFormulario();
    this.claseSeleccionada = null;
    this.error = '';
  }

  resetearFormulario(): void {
    this.archivoVideo = null;
    this.subiendoVideo = false;
    this.progresoSubida = 0;
    this.guardando = false;
    this.formulario = {
      leccion_id: this.leccionId,
      titulo: '',
      descripcion: '',
      contenido_texto: '',
      sena: '',
      tipo_video: 'youtube',
      video_url: '',
      video_id: '',
      imagen_referencia: '',
      gif_demostracion: '',
      orden: this.total + 1,
      duracion_estimada: 10,
      tips: '',
      errores_comunes: '',
      requiere_practica: true,
      intentos_minimos: 3,
      precision_minima: 0.7,
      activa: true
    };
  }

  cargarDatosFormulario(clase: Clase): void {
    this.archivoVideo = null;
    this.subiendoVideo = false;
    this.progresoSubida = 0;
    this.guardando = false;
    this.formulario = {
      leccion_id: this.leccionId,
      titulo: clase.titulo,
      descripcion: clase.descripcion || '',
      contenido_texto: clase.contenido_texto || '',
      sena: clase.sena || '',
      tipo_video: clase.tipo_video,
      video_url: clase.video_url || '',
      video_id: clase.video_id || '',
      imagen_referencia: clase.imagen_referencia || '',
      gif_demostracion: clase.gif_demostracion || '',
      orden: clase.orden,
      duracion_estimada: clase.duracion_estimada || 10,
      tips: clase.tips || '',
      errores_comunes: clase.errores_comunes || '',
      requiere_practica: clase.requiere_practica,
      intentos_minimos: clase.intentos_minimos,
      precision_minima: clase.precision_minima,
      activa: clase.activa
    };
  }

  validarFormulario(): boolean {
    this.error = '';

    if (!this.formulario.titulo || this.formulario.titulo.trim().length < 3) {
      this.error = 'El título debe tener al menos 3 caracteres';
      return false;
    }

    if (this.formulario.requiere_practica) {
      if (!this.formulario.sena || this.formulario.sena.trim().length === 0) {
        this.error = 'La seña es obligatoria cuando se requiere práctica';
        return false;
      }
    }

    if (!this.formulario.orden || this.formulario.orden < 1) {
      this.error = 'El orden debe ser mayor a 0';
      return false;
    }

    return true;
  }

  tieneVideoLocal(clase: Clase | null): boolean {
    if (!clase) {
      return false;
    }
    return !!(clase as Clase & { video_archivo?: string | null }).video_archivo;
  }

  seleccionarVideo(evento: Event): void {
    const input = evento.target as HTMLInputElement;
    const archivo = input.files?.[0] ?? null;

    if (!archivo) {
      this.archivoVideo = null;
      return;
    }

    const extension = archivo.name.split('.').pop()?.toLowerCase() ?? '';

    if (!EXTENSIONES_VIDEO_PERMITIDAS.includes(extension)) {
      this.error = 'Formato de video no permitido. Usa MP4 o WebM';
      this.archivoVideo = null;
      input.value = '';
      return;
    }

    if (archivo.size > TAMANO_MAXIMO_VIDEO) {
      this.error = 'El video supera el tamaño máximo de 300 MB';
      this.archivoVideo = null;
      input.value = '';
      return;
    }

    this.error = '';
    this.archivoVideo = archivo;
  }

  quitarVideoSeleccionado(input: HTMLInputElement): void {
    input.value = '';
    this.archivoVideo = null;
  }

  formatearTamano(bytes: number): string {
    if (bytes >= 1024 * 1024) {
      return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    }
    return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  }

  guardarClase(): void {
    if (this.guardando || this.subiendoVideo || !this.validarFormulario()) {
      return;
    }

    const datosParaEnviar = { ...this.formulario };

    const camposOpcionales = [
      'descripcion', 'contenido_texto', 'sena', 'video_url', 'video_id',
      'imagen_referencia', 'gif_demostracion', 'tips', 'errores_comunes'
    ];

    camposOpcionales.forEach(campo => {
      const valor = (datosParaEnviar as any)[campo];
      if (valor === '' || (typeof valor === 'string' && valor.trim() === '')) {
        (datosParaEnviar as any)[campo] = null;
      }
    });

    const operacion = this.modoEdicion && this.claseSeleccionada?.id
      ? this.clasesService.actualizarClase(this.claseSeleccionada.id, datosParaEnviar as ClaseActualizar)
      : this.clasesService.crearClase(datosParaEnviar);

    this.guardando = true;

    operacion.subscribe({
      next: (response) => {
          this.refrescarVista();
        if (!response.exito) {
          this.guardando = false;
          this.error = response.mensaje || 'Error al guardar clase';
          return;
        }

        const mensajeBase = response.mensaje || (this.modoEdicion ? 'Clase actualizada exitosamente' : 'Clase creada exitosamente');
        const guardada = response.datos ?? this.claseSeleccionada;

        if (this.archivoVideo && guardada?.id) {
          this.subirVideo(guardada, mensajeBase);
        } else {
          this.guardando = false;
          this.finalizarGuardado(mensajeBase);
        }
      },
      error: (err) => {
          this.refrescarVista();
        this.guardando = false;
        console.error('Error al guardar clase:', err);
        this.error = err.error?.detail || err.error?.mensaje || 'Error al guardar clase';
      }
    });
  }

  private subirVideo(clase: Clase, mensajeBase: string): void {
    if (!this.archivoVideo || !clase.id) {
      return;
    }

    this.subiendoVideo = true;
    this.progresoSubida = 0;

    this.clasesService.subirVideoClase(clase.id, this.archivoVideo).subscribe({
      next: (evento) => {
          this.refrescarVista();
        if (evento.type === HttpEventType.UploadProgress && evento.total) {
          this.progresoSubida = Math.round((evento.loaded / evento.total) * 100);
        } else if (evento.type === HttpEventType.Response) {
          this.subiendoVideo = false;
          this.guardando = false;
          this.finalizarGuardado(`${mensajeBase}. Video subido exitosamente`);
        }
      },
      error: (err: HttpErrorResponse) => {
          this.refrescarVista();
        this.subiendoVideo = false;
        this.guardando = false;
        this.progresoSubida = 0;
        this.modoEdicion = true;
        this.claseSeleccionada = clase;
        this.cargarClases();
        this.error = `La clase se guardó, pero no se pudo subir el video: ${err.error?.detail || err.error?.mensaje || 'error desconocido'}`;
      }
    });
  }

  private finalizarGuardado(mensaje: string): void {
    this.alertas.exito(mensaje);
    this.cerrarModal();
    this.cargarClases();
  }

  async eliminarVideoLocal(): Promise<void> {
    const clase = this.claseSeleccionada;

    if (!clase?.id || this.eliminandoVideo || this.subiendoVideo) {
      return;
    }

    if (!await this.alertas.confirmar({ titulo: '¿Eliminar el video subido de esta clase? Se usará el video externo si existe.', peligro: true })) {
      return;
    }

    this.eliminandoVideo = true;

    this.clasesService.eliminarVideoClase(clase.id).subscribe({
      next: (response) => {
          this.refrescarVista();
        this.eliminandoVideo = false;
        if (response.exito) {
          this.claseSeleccionada = { ...clase, video_archivo: null } as Clase;
          this.alertas.exito('Video eliminado exitosamente');
          this.cargarClases();
        } else {
          this.error = response.mensaje || 'Error al eliminar el video';
        }
      },
      error: (err) => {
          this.refrescarVista();
        this.eliminandoVideo = false;
        this.error = err.error?.detail || err.error?.mensaje || 'Error al eliminar el video';
      }
    });
  }

  async eliminarClase(clase: Clase): Promise<void> {
    if (!clase.id) return;

    if (!await this.alertas.confirmar({ titulo: `¿Estás seguro de eliminar la clase "${clase.titulo}"? Esta acción no se puede deshacer.`, peligro: true })) {
      return;
    }

    this.clasesService.eliminarClase(clase.id).subscribe({
      next: (response) => {
          this.refrescarVista();
        if (response.exito) {
          this.alertas.exito('Clase eliminada exitosamente');
          this.cargarClases();
        } else {
          this.error = response.mensaje || 'Error al eliminar clase';
        }
      },
      error: (err) => {
          this.refrescarVista();
        this.error = err.error?.detail || err.error?.mensaje || 'Error al eliminar clase';
        console.error('Error:', err);
      }
    });
  }

  toggleActiva(clase: Clase): void {
    if (!clase.id) return;

    const nuevoEstado = !clase.activa;

    this.clasesService.actualizarClase(clase.id, { activa: nuevoEstado }).subscribe({
      next: (response) => {
          this.refrescarVista();
        if (response.exito) {
          clase.activa = nuevoEstado;
          this.alertas.exito(`Clase ${nuevoEstado ? 'activada' : 'desactivada'} exitosamente`);
        } else {
          this.error = response.mensaje || 'Error al cambiar estado';
        }
      },
      error: (err) => {
          this.refrescarVista();
        this.error = err.error?.detail || err.error?.mensaje || 'Error al cambiar estado';
        console.error('Error:', err);
      }
    });
  }

  extraerVideoId(): void {
    const url = this.formulario.video_url;

    if (!url) {
      this.error = 'Por favor, ingresa primero la URL del video';
      return;
    }

    const videoId = this.clasesService.extraerVideoId(url, this.formulario.tipo_video ?? 'youtube');

    if (videoId) {
      this.formulario.video_id = videoId;
      this.alertas.exito('ID del video extraído exitosamente');
      this.error = '';
    } else {
      this.error = 'No se pudo extraer el ID del video. Verifica que la URL sea correcta.';
    }
  }

  volver(): void {
    this.router.navigate(['/admin/lecciones']);
  }

  get tituloLeccion(): string {
    return this.leccion?.titulo || 'Lección';
  }

  get categoriaNombre(): string {
    if (!this.leccion?.categoria) return '';

    const categorias: { [key: string]: string } = {
      'abecedario': 'Abecedario',
      'numeros': 'Números',
      'saludos': 'Saludos'
    };

    return categorias[this.leccion.categoria] || this.leccion.categoria;
  }

  private refrescarVista(): void {
    this.ngZone.run(() => this.cdr.markForCheck());
  }
}
