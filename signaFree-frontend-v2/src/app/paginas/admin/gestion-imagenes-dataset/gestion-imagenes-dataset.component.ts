import { Component, OnInit, OnDestroy, HostListener, ChangeDetectorRef, effect, inject } from '@angular/core';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { injectQuery, injectQueryClient } from '@tanstack/angular-query-experimental';
import { Subscription, finalize, firstValueFrom } from 'rxjs';
import { DatasetService, VideoDataset, CategoriaDataset, EstadoVideo } from '../../../servicios/dataset.service';
import { ArchivosService } from '../../../servicios/archivos.service';
import { CategoriaService } from '../../../servicios/categoria.service';
import { AlertasService } from '../../../servicios/alertas.service';

const QK_CATEGORIAS = ['categoriasDataset'] as const;
const QK_ESTADISTICAS = ['estadisticasDataset'] as const;

const STALE_CATEGORIAS = 5 * 60 * 1000;
const STALE_ESTADISTICAS = 15 * 1000;

interface OpcionSena {
  sena: string;
  total: number;
}

@Component({
  selector: 'app-gestion-imagenes-dataset',
  templateUrl: './gestion-imagenes-dataset.component.html',
  styleUrls: ['./gestion-imagenes-dataset.component.scss'],
  standalone: false
})
export class GestionImagenesDatasetComponent implements OnInit, OnDestroy {
  private readonly alertas = inject(AlertasService);
  /** Página actual de la tabla (paginada en el servidor con los filtros activos). */
  videosFiltrados: VideoDataset[] = [];

  categorias: CategoriaDataset[] = [];
  categoriaFiltro: number | null = null;
  estadoFiltro: EstadoVideo | null = null;
  senaFiltro: string | null = null;
  /** Conteos por seña con los filtros de categoría y estado (agregados en el servidor). */
  senasDisponibles: OpcionSena[] = [];
  private suscripcionSenas?: Subscription;
  /** Identifica el último pedido de señas: las respuestas anteriores se descartan. */
  private ultimoPedidoSenas = 0;

  pagina = 1;
  porPagina = 10;
  totalFiltrados = 0;
  totalPaginas = 1;
  cargandoPagina = false;
  private suscripcionPagina?: Subscription;
  /** Identifica el último pedido de página: las respuestas de pedidos anteriores se descartan. */
  private ultimoPedidoPagina = 0;

  procesandoMasivo: boolean = false;
  descargandoZip: boolean = false;
  descargandoSena: boolean = false;
  incluirDrive: boolean = false;
  error: string | null = null;
  mensaje: string | null = null;
  videoSeleccionado: VideoDataset | null = null;
  mostrarModal: boolean = false;
  urlVideoLocal: string | null = null;
  cargandoVideo: boolean = false;
  private cacheUrlsSeguras = new Map<number, SafeResourceUrl>();

  opcionesEstado: { valor: EstadoVideo | null; etiqueta: string }[] = [
    { valor: null, etiqueta: 'Todos los estados' },
    { valor: 'aprobado', etiqueta: 'Aprobados' },
    { valor: 'pendiente', etiqueta: 'Pendientes' },
    { valor: 'rechazado', etiqueta: 'Rechazados' }
  ];

  private queryClient = injectQueryClient();
  // Las respuestas HTTP cambian campos planos; markForCheck asegura que la tabla se redibuje.
  private cdr = inject(ChangeDetectorRef);

  private categoriasQuery = injectQuery(() => ({
    queryKey: QK_CATEGORIAS,
    queryFn: () => firstValueFrom(this.datasetService.listarCategorias()),
    staleTime: STALE_CATEGORIAS
  }));

  /** Totales globales (no dependen de los filtros): agregados en el servidor, sin listar videos. */
  private estadisticasQuery = injectQuery(() => ({
    queryKey: QK_ESTADISTICAS,
    queryFn: () => firstValueFrom(this.datasetService.obtenerEstadisticas(true)),
    staleTime: STALE_ESTADISTICAS
  }));

  constructor(private datasetService: DatasetService,
    private sanitizer: DomSanitizer,
    private archivosService: ArchivosService,
    private categoriaService: CategoriaService) {
    effect(() => {
      const res = this.categoriasQuery.data();
      if (res?.exito && res.datos) {
        this.categorias = res.datos;
      }
    });

    effect(() => {
      if (this.estadisticasQuery.isError()) {
        const err = this.estadisticasQuery.error() as any;
        console.error('Error completo:', err);
        this.error = 'No se pudieron cargar las estadísticas: ' + (err?.error?.mensaje || err?.message);
      }
    });
  }

  /** Solo la tabla muestra su propio estado de carga; señas y estadísticas no bloquean la tabla. */
  get cargando(): boolean {
    return this.cargandoPagina;
  }

  ngOnInit(): void {
    this.cargarSenas();
    this.cargarPaginaVideos();
  }

  ngOnDestroy(): void {
    this.suscripcionPagina?.unsubscribe();
    this.suscripcionSenas?.unsubscribe();
  }

  cargarCategorias(): void {
    this.queryClient.invalidateQueries({ queryKey: QK_CATEGORIAS });
  }

  cargarTodosLosVideos(): void {
    this.error = null;
    this.mensaje = null;
    this.refrescarVideos();
  }

  /** Recarga estadísticas, señas y la página visible (tras una acción sobre un video). */
  private refrescarVideos(): void {
    this.queryClient.invalidateQueries({ queryKey: QK_ESTADISTICAS });
    this.cargarSenas();
    this.cargarPaginaVideos();
  }

  /** Pide al servidor los conteos por seña con los filtros de categoría y estado. */
  private cargarSenas(): void {
    const pedido = ++this.ultimoPedidoSenas;

    this.suscripcionSenas?.unsubscribe();
    this.suscripcionSenas = this.datasetService.obtenerSenas({
      categoriaId: this.categoriaFiltro ?? undefined,
      estado: this.estadoFiltro ?? undefined
    }).subscribe((res) => {
      if (pedido !== this.ultimoPedidoSenas) return;

      this.senasDisponibles = res.exito
        ? res.datos.map(s => ({ sena: s.sena, total: s.total_videos }))
        : [];
      this.cdr.markForCheck();

      // Si la seña elegida ya no existe con estos filtros, se quita y se recarga la tabla.
      if (this.senaFiltro !== null && !this.senasDisponibles.some(s => s.sena === this.senaFiltro)) {
        this.senaFiltro = null;
        this.pagina = 1;
        this.cargarPaginaVideos();
      }
    }, (err) => {
      if (pedido !== this.ultimoPedidoSenas) return;
      console.error('Error al cargar señas:', err);
      this.senasDisponibles = [];
      this.error = 'No se pudo cargar la lista de señas: ' + (err?.message || 'error desconocido');
    });
  }

  /** Pide a la API solo la página visible, con los mismos filtros que la tabla. */
  private cargarPaginaVideos(): void {
    const pedido = ++this.ultimoPedidoPagina;
    this.cargandoPagina = true;

    this.suscripcionPagina?.unsubscribe();
    this.suscripcionPagina = this.datasetService.listarTodosLosVideos({
      categoriaId: this.categoriaFiltro ?? undefined,
      estado: this.estadoFiltro ?? undefined,
      sena: this.senaFiltro ?? undefined,
      pagina: this.pagina,
      por_pagina: this.porPagina
    }).pipe(
      // Pase lo que pase (respuesta, error o cancelación), el último pedido libera la carga.
      finalize(() => {
        if (pedido === this.ultimoPedidoPagina) this.cargandoPagina = false;
        this.cdr.markForCheck();
      })
    ).subscribe({
      next: (res) => {
        if (pedido !== this.ultimoPedidoPagina) return;
        this.cargandoPagina = false;
        this.cdr.markForCheck();
        if (!res.exito) {
          this.error = res.mensaje || 'Error al cargar videos';
          this.vaciarPagina();
          return;
        }
        // Si la página quedó fuera de rango (p. ej. tras eliminar el último video), vuelve a la última.
        if (res.datos.length === 0 && res.total > 0 && this.pagina > 1) {
          this.pagina = res.total_paginas;
          this.cargarPaginaVideos();
          return;
        }
        this.videosFiltrados = res.datos;
        this.totalFiltrados = res.total;
        this.totalPaginas = res.total_paginas;
        this.pagina = res.pagina;
        this.porPagina = res.por_pagina;
        this.sincronizarVideoSeleccionado();
      },
      error: (err) => {
        if (pedido !== this.ultimoPedidoPagina) return;
        this.cargandoPagina = false;
        this.cdr.markForCheck();
        this.error = 'Error al cargar videos: ' + (err?.message || 'error desconocido');
        this.vaciarPagina();
      },
    });
  }

  private vaciarPagina(): void {
    this.videosFiltrados = [];
    this.totalFiltrados = 0;
    this.totalPaginas = 1;
  }

  cambiarPagina(pagina: number): void {
    this.pagina = pagina;
    this.cargarPaginaVideos();
  }

  cambiarPorPagina(porPagina: number): void {
    this.porPagina = porPagina;
    this.pagina = 1;
    this.cargarPaginaVideos();
  }

  /** Recalcula señas y pide la página de la tabla con los filtros actuales. */
  aplicarFiltros(): void {
    this.cargarSenas();
    this.cargarPaginaVideos();
  }

  /** Cualquier cambio de filtro vuelve a la página 1. */
  onCategoriaChange(): void {
    this.pagina = 1;
    this.aplicarFiltros();
  }

  onEstadoChange(): void {
    this.pagina = 1;
    this.aplicarFiltros();
  }

  onSenaChange(): void {
    this.pagina = 1;
    this.aplicarFiltros();
  }

  limpiarFiltros(): void {
    this.categoriaFiltro = null;
    this.estadoFiltro = null;
    this.senaFiltro = null;
    this.pagina = 1;
    this.aplicarFiltros();
  }

  verVideo(video: VideoDataset): void {
    this.videoSeleccionado = video;
    this.mostrarModal = true;
    this.urlVideoLocal = null;

    if (this.esVideoDeDrive(video)) {
      this.cargandoVideo = false;
      return;
    }

    this.cargandoVideo = true;
    this.archivosService.urlVideoDataset(video.id).subscribe({
      next: (respuesta) => {
        if (this.videoSeleccionado?.id !== video.id) return;
        this.urlVideoLocal = respuesta.url;
        this.cargandoVideo = false;
        this.cdr.markForCheck();
      },
      error: () => {
        if (this.videoSeleccionado?.id !== video.id) return;
        this.urlVideoLocal = null;
        this.cargandoVideo = false;
        this.cdr.markForCheck();
      }
    });
  }

  cerrarModal(): void {
    this.mostrarModal = false;
    this.videoSeleccionado = null;
    this.urlVideoLocal = null;
    this.cargandoVideo = false;
  }

  get indiceVideoActual(): number {
    const id = this.videoSeleccionado?.id;
    if (id === undefined) return -1;
    return this.videosFiltrados.findIndex(v => v.id === id);
  }

  get hayVideoAnterior(): boolean {
    return this.indiceVideoActual > 0;
  }

  get hayVideoSiguiente(): boolean {
    const i = this.indiceVideoActual;
    return i >= 0 && i < this.videosFiltrados.length - 1;
  }

  videoAnterior(): void {
    this.moverVideo(-1);
  }

  videoSiguiente(): void {
    this.moverVideo(1);
  }

  private moverVideo(delta: number): void {
    const i = this.indiceVideoActual;
    if (i < 0) return;

    const destino = this.videosFiltrados[i + delta];
    if (destino) {
      this.verVideo(destino);
    }
  }

  @HostListener('document:keydown', ['$event'])
  onTeclado(event: KeyboardEvent): void {
    if (!this.mostrarModal) return;

    const objetivo = event.target as HTMLElement | null;
    const etiqueta = objetivo?.tagName;
    if (etiqueta === 'VIDEO' || etiqueta === 'INPUT' || etiqueta === 'SELECT' || etiqueta === 'TEXTAREA') {
      return;
    }

    if (event.key === 'ArrowLeft') {
      event.preventDefault();
      this.videoAnterior();
    } else if (event.key === 'ArrowRight') {
      event.preventDefault();
      this.videoSiguiente();
    } else if (event.key === 'Escape') {
      this.cerrarModal();
    }
  }

  private sincronizarVideoSeleccionado(): void {
    if (!this.videoSeleccionado) return;

    const id = this.videoSeleccionado.id;
    const actualizado = this.videosFiltrados.find(v => v.id === id);
    if (actualizado) {
      this.videoSeleccionado = actualizado;
    }
  }

  private videoDestinoTrasAccion(video: VideoDataset): VideoDataset | null {
    const i = this.videosFiltrados.findIndex(v => v.id === video.id);
    if (i < 0) return null;
    return this.videosFiltrados[i + 1] ?? null;
  }

  private avanzarTrasAccion(video: VideoDataset, destino: VideoDataset | null): void {
    if (!this.mostrarModal || this.videoSeleccionado?.id !== video.id) return;

    if (destino) {
      this.verVideo(destino);
    } else {
      this.cerrarModal();
    }
  }


  esVideoDeDrive(video: VideoDataset): boolean {
    return !!(video.drive_file_id || video.drive_url);
  }

  obtenerUrlEmbedDrive(video: VideoDataset): string {
    if (video.drive_file_id) {
      return `https://drive.google.com/file/d/${video.drive_file_id}/preview`;
    }
    if (video.drive_url) {
      const match = video.drive_url.match(/\/d\/([a-zA-Z0-9_-]+)/);
      if (match) {
        return `https://drive.google.com/file/d/${match[1]}/preview`;
      }
    }
    return '';
  }

  obtenerUrlEmbedDriveSegura(video: VideoDataset): SafeResourceUrl {
    if (this.cacheUrlsSeguras.has(video.id)) {
      return this.cacheUrlsSeguras.get(video.id)!;
    }
    const url = this.obtenerUrlEmbedDrive(video);
    const urlSegura = this.sanitizer.bypassSecurityTrustResourceUrl(url);
    this.cacheUrlsSeguras.set(video.id, urlSegura);
    return urlSegura;
  }

  obtenerEstadoVideo(video: VideoDataset): string {
    if (video.aprobado) return 'aprobado';
    if (video.rechazado) return 'rechazado';
    return 'pendiente';
  }

  obtenerClaseEstado(video: VideoDataset): string {
    const estado = this.obtenerEstadoVideo(video);
    switch (estado) {
      case 'aprobado': return 'badge bg-success';
      case 'rechazado': return 'badge bg-danger';
      case 'pendiente': return 'badge bg-warning text-dark';
      default: return 'badge bg-secondary';
    }
  }

  async aprobarVideo(video: VideoDataset): Promise<void> {
    if (!await this.alertas.confirmar({ titulo: `¿Aprobar el video de la seña "${video.sena}"?`, peligro: false })) {
      return;
    }

    const destino = this.videoDestinoTrasAccion(video);

    this.datasetService.aprobarVideo(video.id, true).subscribe({
      next: (response) => {
        if (response.exito) {
          this.mensaje = 'Video aprobado exitosamente';
          this.refrescarVideos();
          this.avanzarTrasAccion(video, destino);
        } else {
          this.error = response.mensaje || 'Error al aprobar video';
        }
      },
      error: (err) => {
        this.error = 'Error al aprobar video: ' + (err.error?.mensaje || err.message);
        console.error(err);
      }
    });
  }

  async rechazarVideo(video: VideoDataset): Promise<void> {
    if (!await this.alertas.confirmar({ titulo: `¿Rechazar el video de la seña "${video.sena}"?`, peligro: false })) {
      return;
    }

    const destino = this.videoDestinoTrasAccion(video);

    this.datasetService.rechazarVideo(video.id).subscribe({
      next: (response) => {
        if (response.exito) {
          this.mensaje = 'Video rechazado';
          this.refrescarVideos();
          this.avanzarTrasAccion(video, destino);
        } else {
          this.error = response.mensaje || 'Error al rechazar video';
        }
      },
      error: (err) => {
        this.error = 'Error al rechazar video: ' + (err.error?.mensaje || err.message);
        console.error(err);
      }
    });
  }

  async eliminarVideo(video: VideoDataset): Promise<void> {
    if (!await this.alertas.confirmar({ titulo: `¿Eliminar PERMANENTEMENTE el video de "${video.sena}"?\n\n` +
      `Esta acción eliminará:\n` +
      `• El archivo físico del servidor\n` +
      `• El registro de la base de datos\n\n` +
      `Esta acción NO se puede deshacer.`, peligro: true })) {
      return;
    }

    const destino = this.videoDestinoTrasAccion(video);

    this.datasetService.eliminarVideo(video.id).subscribe({
      next: (response) => {
        if (response.exito) {
          this.mensaje = 'Video eliminado permanentemente';
          this.refrescarVideos();
          this.avanzarTrasAccion(video, destino);
        } else {
          this.error = response.mensaje || 'Error al eliminar video';
        }
      },
      error: (err) => {
        this.error = 'Error al eliminar video: ' + (err.error?.mensaje || err.message);
        console.error(err);
      }
    });
  }

  async aprobarTodos(): Promise<void> {
    if (this.videosFiltrados.length === 0) {
      this.mensaje = 'No hay videos para aprobar';
      return;
    }

    if (!await this.alertas.confirmar({ titulo: `¿Aprobar los ${this.videosFiltrados.length} videos de esta página?`, peligro: false })) {
      return;
    }

    this.procesandoMasivo = true;
    this.aprobarEnLote(this.videosFiltrados);
  }

  async eliminarTodos(): Promise<void> {
    if (this.videosFiltrados.length === 0) {
      this.mensaje = 'No hay videos para eliminar';
      return;
    }

    if (!await this.alertas.confirmar({
      titulo: '⚠️ ADVERTENCIA ⚠️',
      texto: `¿Eliminar PERMANENTEMENTE los ${this.videosFiltrados.length} videos de esta página?

Esta acción:
• Eliminará los archivos físicos del servidor
• Eliminará los registros de la base de datos
• NO SE PUEDE DESHACER

¿Estás seguro de continuar?`,
      peligro: true
    })) {
      return;
    }

    const confirmacionFinal = await this.alertas.pedirTexto({
      titulo: 'Confirmación final',
      texto: 'Para confirmar, escribe "ELIMINAR" en mayúsculas:',
      validar: valor => valor === 'ELIMINAR' ? null : 'Debes escribir ELIMINAR en mayúsculas'
    });
    if (confirmacionFinal !== 'ELIMINAR') {
      this.mensaje = 'Operación cancelada';
      return;
    }

    this.procesandoMasivo = true;
    this.eliminarEnLote(this.videosFiltrados);
  }

  descargarSena(): void {
    if (this.descargandoSena || this.senaFiltro === null) {
      return;
    }

    const sena = this.senaFiltro;

    this.descargandoSena = true;
    this.error = null;
    this.mensaje = null;

    this.datasetService.descargarVideos({
      sena,
      categoriaId: this.categoriaFiltro ?? undefined,
      estado: this.estadoFiltro ?? undefined
    }).subscribe({
      next: (resultado) => {
        this.datasetService.guardarArchivo(resultado.blob, resultado.nombre);

        let texto = `ZIP de la seña "${sena}" descargado correctamente`;
        if (resultado.incluidos > 0) {
          texto += ` (${resultado.incluidos} videos)`;
        }
        if (resultado.omitidos > 0) {
          texto += `. ${resultado.omitidos} videos no están en el servidor y quedaron listados en LEEME.txt`;
        }

        this.mensaje = texto;
        this.descargandoSena = false;
      },
      error: (err: Error) => {
        this.error = 'Error al descargar la seña: ' + err.message;
        this.descargandoSena = false;
      }
    });
  }

  async descargarZip(): Promise<void> {
    if (this.descargandoZip) {
      return;
    }

    this.descargandoZip = true;
    this.error = null;
    this.mensaje = null;

    try {
      const blob = await firstValueFrom(
        this.categoriaService.descargarDatasetZip({
          categoria_id: this.categoriaFiltro ?? undefined,
          solo_aprobados: true,
          incluir_drive: this.incluirDrive
        })
      );

      const url = URL.createObjectURL(blob);
      const enlace = document.createElement('a');
      enlace.href = url;
      enlace.download = this.nombreArchivoZip();
      document.body.appendChild(enlace);
      enlace.click();
      document.body.removeChild(enlace);
      URL.revokeObjectURL(url);

      this.mensaje = 'ZIP generado y descargado correctamente';
    } catch (err) {
      this.error = 'Error al descargar el ZIP: ' + await this.mensajeDeError(err);
    } finally {
      this.descargandoZip = false;
    }
  }

  private nombreArchivoZip(): string {
    const ahora = new Date();
    const dos = (n: number) => String(n).padStart(2, '0');
    const fecha = `${ahora.getFullYear()}${dos(ahora.getMonth() + 1)}${dos(ahora.getDate())}`;
    const hora = `${dos(ahora.getHours())}${dos(ahora.getMinutes())}`;
    return `dataset_signafree_${fecha}_${hora}.zip`;
  }

  private async mensajeDeError(err: any): Promise<string> {
    const cuerpo = err?.error;

    if (cuerpo instanceof Blob) {
      try {
        const texto = await cuerpo.text();
        const json = JSON.parse(texto);
        return json.mensaje || json.detail || texto;
      } catch {
        return err?.message || 'Error desconocido';
      }
    }

    return cuerpo?.mensaje || err?.message || 'Error desconocido';
  }

  private async aprobarEnLote(videos: VideoDataset[]): Promise<void> {
    let totalAprobados = 0;
    let totalErrores = 0;

    for (const video of videos) {
      try {
        const response = await firstValueFrom(this.datasetService.aprobarVideo(video.id, true));

        if (response?.exito) {
          totalAprobados++;
        } else {
          totalErrores++;
        }

        this.mensaje = `Procesando: ${totalAprobados + totalErrores}/${videos.length} (${totalAprobados} exitosos)`;
      } catch (error) {
        console.error(`Error aprobando video ${video.id}:`, error);
        totalErrores++;
      }
    }

    this.procesandoMasivo = false;
    this.mensaje = `Se aprobaron ${totalAprobados} videos. Errores: ${totalErrores}`;
    this.refrescarVideos();
  }

  private async eliminarEnLote(videos: VideoDataset[]): Promise<void> {
    let totalEliminados = 0;
    let totalErrores = 0;

    for (const video of videos) {
      try {
        const response = await firstValueFrom(this.datasetService.eliminarVideo(video.id));

        if (response?.exito) {
          totalEliminados++;
        } else {
          totalErrores++;
        }

        this.mensaje = `Eliminando: ${totalEliminados + totalErrores}/${videos.length} (${totalEliminados} eliminados)`;
      } catch (error) {
        console.error(`Error eliminando video ${video.id}:`, error);
        totalErrores++;
      }
    }

    this.procesandoMasivo = false;
    this.mensaje = `Se eliminaron ${totalEliminados} videos permanentemente. Errores: ${totalErrores}`;
    this.refrescarVideos();
  }

  manejarErrorVideo(event: any, video: VideoDataset): void {
    console.error('Error cargando video:', video, event);
    const videoElement = event.target as HTMLVideoElement;
    videoElement.style.display = 'none';
  }

  get totalVideos(): number {
    return this.totalFiltrados;
  }

  get estadisticas() {
    const datos = this.estadisticasQuery.data()?.datos;
    return {
      total: datos?.total_videos ?? 0,
      aprobados: datos?.videos_aprobados ?? 0,
      pendientes: datos?.total_pendientes ?? 0,
      rechazados: datos?.total_rechazados ?? 0,
      filtrados: this.totalFiltrados
    };
  }
}