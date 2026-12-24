import { Component, OnInit, computed, effect, signal, inject, ChangeDetectorRef, NgZone } from '@angular/core';
import { injectMutation, injectQuery, injectQueryClient } from '@tanstack/angular-query-experimental';
import { firstValueFrom } from 'rxjs';
import { AdminService } from '../../../servicios/admin.service';
import { RolesService } from '../../../servicios/roles.service';
import { EstadisticasService, EstadisticasGenerales, LeccionPopular } from '../../../servicios/estadisticas.service';
import { Usuario } from '../../../modelos/usuario.model';
import { Rol, Permiso, PermisosPorModulo } from '../../../modelos/rol.model';
import * as XLSX from 'xlsx';
import jsPDF from 'jspdf';
import 'jspdf-autotable';
import { AlertasService } from '../../../servicios/alertas.service';

declare module 'jspdf' {
  interface jsPDF {
    autoTable: (options: any) => jsPDF;
  }
}

const QK_USUARIOS = ['usuariosAdmin'] as const;
const QK_ROLES = ['rolesAdmin'] as const;
const QK_PERMISOS_CATALOGO = ['permisosCatalogo'] as const;
const STALE_USUARIOS = 30 * 1000;
const STALE_ROLES = 60 * 1000;
const STALE_PERMISOS_CATALOGO = 5 * 60 * 1000;
const STALE_ESTADISTICAS_MODAL = 60 * 1000;
const POR_PAGINA_EXPORTACION = 100;

interface ConsultaUsuarios {
  pagina: number;
  porPagina: number;
  q: string;
  activo?: boolean;
}

@Component({
  selector: 'app-gestion-usuarios',
  templateUrl: './gestion-usuarios.component.html',
  styleUrls: ['./gestion-usuarios.component.scss'],
  standalone: false
})
export class GestionUsuariosComponent implements OnInit {
  private readonly ngZone = inject(NgZone);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly alertas = inject(AlertasService);
  usuarios: Usuario[] = [];
  usuariosFiltrados: Usuario[] = [];
  roles: Rol[] = [];
  error: string | null = null;
  filtroTexto: string = '';
  filtroEstado: string = 'todos';
  paginaActual: number = 1;
  usuariosPorPagina: number = 10;
  total: number = 0;
  totalPaginas: number = 1;
  usuarioSeleccionado: Usuario | null = null;

  estadisticasGenerales: EstadisticasGenerales | null = null;
  leccionesPopulares: LeccionPopular[] = [];
  fechaInicioModal: string = '';
  fechaFinModal: string = '';

  mostrarModalEdicion: boolean = false;
  usuarioEditando: Usuario | null = null;
  formEdicion = {
    nombre_usuario: ''
  };

  mostrarModalRol: boolean = false;
  usuarioCambiandoRol: Usuario | null = null;
  rolIdSeleccionado: number | null = null;

  mostrarModalPermisosRol: boolean = false;
  rolPermisosEditando: Rol | null = null;
  permisosSeleccionados: number[] = [];

  usuarioIdEnAccion = signal<number | null>(null);

  Math = Math;

  private readonly consulta = signal<ConsultaUsuarios>({
    pagina: 1,
    porPagina: 10,
    q: '',
    activo: undefined
  });

  private queryClient = injectQueryClient();

  private usuariosQuery = injectQuery(() => {
    const consulta = this.consulta();
    return {
      queryKey: [...QK_USUARIOS, consulta],
      queryFn: () => firstValueFrom(this.adminService.listarUsuarios({
        q: consulta.q,
        activo: consulta.activo,
        pagina: consulta.pagina,
        por_pagina: consulta.porPagina
      })),
      staleTime: STALE_USUARIOS
    };
  });

  private rolesQuery = injectQuery(() => ({
    queryKey: QK_ROLES,
    queryFn: () => firstValueFrom(this.rolesService.listarRoles()),
    staleTime: STALE_ROLES
  }));

  private permisosQuery = injectQuery(() => ({
    queryKey: QK_PERMISOS_CATALOGO,
    queryFn: () => firstValueFrom(this.rolesService.listarPermisos()),
    staleTime: STALE_PERMISOS_CATALOGO
  }));

  private filtroEstadisticasModal = signal<{ usuarioId: number; inicio: string; fin: string } | null>(null);

  private estadisticasModalQuery = injectQuery(() => {
    const filtro = this.filtroEstadisticasModal();
    return {
      queryKey: ['estadisticasUsuarioModal', filtro?.usuarioId, filtro?.inicio, filtro?.fin],
      queryFn: () => firstValueFrom(
        this.estadisticasService.obtenerEstadisticasRangoFechas(filtro!.inicio, filtro!.fin)
      ),
      staleTime: STALE_ESTADISTICAS_MODAL,
      enabled: !!filtro
    };
  });

  permisosPorModulo = computed<PermisosPorModulo[]>(() =>
    this.rolesService.agruparPermisosPorModulo(this.permisosQuery.data() ?? [])
  );

  cargandoPermisosCatalogo = computed(() => this.permisosQuery.isPending());

  private guardarEdicionMutation = injectMutation(() => ({
    mutationFn: (payload: { id: number; datos: any }) =>
      firstValueFrom(this.adminService.actualizarUsuario(payload.id, payload.datos)),
    onSuccess: () => {
      this.alertas.exito('Usuario actualizado exitosamente');
      this.cerrarModalEdicion();
      this.queryClient.invalidateQueries({ queryKey: QK_USUARIOS });
    },
    onError: (err: any) => {
      console.error('Error al actualizar usuario:', err);
      this.alertas.error(err.error?.detail || 'Error al actualizar usuario');
    }
  }));

  private guardarRolMutation = injectMutation(() => ({
    mutationFn: (payload: { usuarioId: number; rolId: number }) =>
      firstValueFrom(this.adminService.asignarRol(payload.usuarioId, payload.rolId)),
    onSuccess: () => {
      this.alertas.exito('Rol actualizado exitosamente');
      this.cerrarModalRol();
      this.queryClient.invalidateQueries({ queryKey: QK_USUARIOS });
    },
    onError: (err: any) => {
      console.error('Error al asignar rol:', err);
      this.alertas.error(err.error?.detail || 'Error al asignar rol');
    }
  }));

  private guardarPermisosRolMutation = injectMutation(() => ({
    mutationFn: (payload: { rolId: number; permisos_ids: number[] }) =>
      firstValueFrom(this.rolesService.asignarPermisos(payload.rolId, { permisos_ids: payload.permisos_ids })),
    onSuccess: () => {
      this.alertas.exito('Permisos del rol actualizados exitosamente');
      this.cerrarModalPermisosRol();
      this.queryClient.invalidateQueries({ queryKey: QK_ROLES });
      this.queryClient.invalidateQueries({ queryKey: QK_USUARIOS });
    },
    onError: (err: any) => {
      console.error('Error al asignar permisos:', err);
      this.alertas.error(err.error?.detail || 'Error al actualizar permisos');
    }
  }));

  private cambiarEstadoMutation = injectMutation(() => ({
    mutationFn: (payload: { id: number; activo: boolean }) =>
      firstValueFrom(this.adminService.cambiarEstadoUsuario(payload.id, payload.activo)),
    onSuccess: (response: any, payload) => {
      const accion = payload.activo ? 'activado' : 'desactivado';
      this.alertas.exito(response?.mensaje || `Usuario ${accion} correctamente`);
      this.queryClient.invalidateQueries({ queryKey: QK_USUARIOS });
    },
    onError: (err: any) => {
      console.error('Error al cambiar estado:', err);
      this.alertas.error('Error al cambiar el estado del usuario');
    },
    onSettled: () => {
      this.usuarioIdEnAccion.set(null);
    }
  }));

  private eliminarUsuarioMutation = injectMutation(() => ({
    mutationFn: (id: number) => firstValueFrom(this.adminService.eliminarUsuario(id)),
    onSuccess: () => {
      this.alertas.exito('Usuario eliminado exitosamente');
      this.queryClient.invalidateQueries({ queryKey: QK_USUARIOS });
    },
    onError: (err: any) => {
      console.error('Error al eliminar usuario:', err);
      this.alertas.error(err.error?.detail || 'Error al eliminar usuario');
    },
    onSettled: () => {
      this.usuarioIdEnAccion.set(null);
    }
  }));

  guardandoEdicion = computed(() => this.guardarEdicionMutation.isPending());
  guardandoRol = computed(() => this.guardarRolMutation.isPending());
  guardandoPermisos = computed(() => this.guardarPermisosRolMutation.isPending());

  constructor(
    private adminService: AdminService,
    private rolesService: RolesService,
    private estadisticasService: EstadisticasService
  ) {
    effect(() => {
      const response = this.usuariosQuery.data();
      if (response) {
        this.usuarios = (response.datos || []).filter(u => !u.es_admin);
        this.usuariosFiltrados = this.usuarios;
        this.paginaActual = response.pagina;
        this.usuariosPorPagina = response.por_pagina;
        this.total = response.total;
        this.totalPaginas = response.total_paginas;
        this.refrescarVista();
      }
    });

    effect(() => {
      if (this.usuariosQuery.isError()) {
        console.error('Error:', this.usuariosQuery.error());
        this.error = 'Error al cargar usuarios';
        this.refrescarVista();
      }
    });

    effect(() => {
      const roles = this.rolesQuery.data();
      if (roles) {
        this.roles = roles.filter(r => r.activo);
        this.refrescarVista();
      }
    });

    effect(() => {
      const response = this.estadisticasModalQuery.data();
      if (response) {
        this.estadisticasGenerales = response.estadisticas_generales;
        this.leccionesPopulares = response.lecciones_populares || [];
        this.refrescarVista();
      }
    });

    effect(() => {
      if (this.estadisticasModalQuery.isError()) {
        console.error('Error al cargar estadísticas:', this.estadisticasModalQuery.error());
        this.estadisticasGenerales = null;
        this.leccionesPopulares = [];
        this.refrescarVista();
      }
    });
  }

  get cargando(): boolean {
    return this.usuariosQuery.isPending();
  }

  get cargandoEstadisticas(): boolean {
    return this.estadisticasModalQuery.isPending() || this.estadisticasModalQuery.isFetching();
  }

  ngOnInit(): void {
  }

  cargarUsuarios(): void {
    this.error = null;
    this.queryClient.invalidateQueries({ queryKey: QK_USUARIOS });
  }

  verEstadisticas(usuario: Usuario): void {
    this.usuarioSeleccionado = usuario;
    this.establecerFechasPorDefectoModal();
    this.cargarEstadisticasModal();
  }

  establecerFechasPorDefectoModal(): void {
    const hoy = new Date();
    const haceUnMes = new Date();
    haceUnMes.setMonth(hoy.getMonth() - 1);

    this.fechaFinModal = hoy.toISOString().split('T')[0];
    this.fechaInicioModal = haceUnMes.toISOString().split('T')[0];
  }

  cargarEstadisticasModal(): void {
    if (!this.usuarioSeleccionado) return;
    this.filtroEstadisticasModal.set({
      usuarioId: this.usuarioSeleccionado.id,
      inicio: this.fechaInicioModal,
      fin: this.fechaFinModal
    });
  }

  aplicarFiltrosEstadisticas(): void {
    this.cargarEstadisticasModal();
  }

  limpiarFiltrosEstadisticas(): void {
    this.establecerFechasPorDefectoModal();
    this.cargarEstadisticasModal();
  }

  cerrarEstadisticas(): void {
    this.usuarioSeleccionado = null;
    this.estadisticasGenerales = null;
    this.leccionesPopulares = [];
    this.filtroEstadisticasModal.set(null);
  }

  abrirModalEdicion(usuario: Usuario): void {
    this.usuarioEditando = usuario;
    this.formEdicion = {
      nombre_usuario: usuario.nombre_usuario || ''
    };
    this.mostrarModalEdicion = true;
  }

  cerrarModalEdicion(): void {
    if (this.guardandoEdicion()) {
      return;
    }
    this.mostrarModalEdicion = false;
    this.usuarioEditando = null;
  }

  guardarEdicion(): void {
    if (!this.usuarioEditando || this.guardandoEdicion()) return;

    this.guardarEdicionMutation.mutate({
      id: this.usuarioEditando.id,
      datos: { nombre_usuario: this.formEdicion.nombre_usuario }
    });
  }

  abrirModalRol(usuario: Usuario): void {
    this.usuarioCambiandoRol = usuario;
    this.rolIdSeleccionado = usuario.rol?.id ?? null;
    this.mostrarModalRol = true;
  }

  cerrarModalRol(): void {
    if (this.guardandoRol()) {
      return;
    }
    this.mostrarModalRol = false;
    this.usuarioCambiandoRol = null;
    this.rolIdSeleccionado = null;
  }

  guardarRol(): void {
    if (!this.usuarioCambiandoRol || this.rolIdSeleccionado === null || this.guardandoRol()) return;

    this.guardarRolMutation.mutate({
      usuarioId: this.usuarioCambiandoRol.id,
      rolId: this.rolIdSeleccionado
    });
  }

  abrirModalPermisosRol(): void {
    if (this.rolIdSeleccionado === null) return;

    const rol = this.roles.find(r => r.id === this.rolIdSeleccionado);
    if (!rol) return;

    this.rolPermisosEditando = rol;
    this.permisosSeleccionados = rol.permisos.map(p => p.id);
    this.mostrarModalPermisosRol = true;
  }

  cerrarModalPermisosRol(): void {
    if (this.guardandoPermisos()) {
      return;
    }
    this.mostrarModalPermisosRol = false;
    this.rolPermisosEditando = null;
    this.permisosSeleccionados = [];
  }

  togglePermisoRol(permisoId: number): void {
    const indice = this.permisosSeleccionados.indexOf(permisoId);
    if (indice >= 0) {
      this.permisosSeleccionados.splice(indice, 1);
    } else {
      this.permisosSeleccionados.push(permisoId);
    }
  }

  tienePermisoSeleccionadoRol(permisoId: number): boolean {
    return this.permisosSeleccionados.includes(permisoId);
  }

  async guardarPermisosRol(): Promise<void> {
    if (!this.rolPermisosEditando || this.guardandoPermisos()) return;

    this.guardarPermisosRolMutation.mutate({
      rolId: this.rolPermisosEditando.id,
      permisos_ids: this.permisosSeleccionados
    });
  }

  async eliminarUsuario(usuario: Usuario): Promise<void> {
    if (this.usuarioIdEnAccion() !== null) return;

    const confirmacion = await this.alertas.confirmar({
      titulo: `¿Estás seguro de eliminar al usuario "${usuario.nombre_usuario}"?`,
      texto: `Esta acción es IRREVERSIBLE y eliminará:
- Todos sus progresos
- Todas sus estadísticas
- Todos sus datos personales

¿Deseas continuar?`,
      peligro: true
    });

    if (!confirmacion) return;

    const confirmacionFinal = await this.alertas.confirmar({
      titulo: 'ÚLTIMA ADVERTENCIA',
      texto: `Estás a punto de eliminar permanentemente al usuario:
${usuario.nombre_usuario} (${usuario.email})

Esta acción NO se puede deshacer. ¿Continuar?`,
      peligro: true
    });

    if (!confirmacionFinal) return;

    this.usuarioIdEnAccion.set(usuario.id);
    this.eliminarUsuarioMutation.mutate(usuario.id);
  }

  async cambiarEstadoUsuario(usuario: Usuario): Promise<void> {
    if (this.usuarioIdEnAccion() !== null) return;

    const nuevoEstado = !usuario.activo;
    const accion = nuevoEstado ? 'activar' : 'desactivar';

    if (await this.alertas.confirmar({ titulo: `¿Estás seguro de ${accion} al usuario ${usuario.nombre_usuario}?`, peligro: false })) {
      this.usuarioIdEnAccion.set(usuario.id);
      this.cambiarEstadoMutation.mutate({ id: usuario.id, activo: nuevoEstado });
    }
  }

  limpiarFiltros(): void {
    this.filtroTexto = '';
    this.filtroEstado = 'todos';
    this.aplicarFiltros();
  }

  /** Los filtros se aplican en el servidor: cualquier cambio vuelve a la página 1. */
  aplicarFiltros(): void {
    this.paginaActual = 1;
    this.consulta.update(c => ({
      ...c,
      pagina: 1,
      q: (this.filtroTexto ?? '').trim(),
      activo: this.activoSegunFiltro()
    }));
  }

  private activoSegunFiltro(): boolean | undefined {
    if (this.filtroEstado === 'activos') return true;
    if (this.filtroEstado === 'inactivos') return false;
    return undefined;
  }

  get usuariosPaginados(): Usuario[] {
    return this.usuariosFiltrados;
  }

  cambiarPagina(pagina: number): void {
    if (pagina >= 1 && pagina <= this.totalPaginas && pagina !== this.paginaActual) {
      this.paginaActual = pagina;
      this.consulta.update(c => ({ ...c, pagina }));
    }
  }

  cambiarPorPagina(porPagina: number): void {
    this.usuariosPorPagina = porPagina;
    this.paginaActual = 1;
    this.consulta.update(c => ({ ...c, porPagina, pagina: 1 }));
  }

  /** Obtiene todas las páginas con los filtros actuales para exportar el listado completo. */
  private async obtenerUsuariosParaExportar(): Promise<Usuario[]> {
    const consulta = this.consulta();
    const todos: Usuario[] = [];
    let pagina = 1;
    let paginasTotales = 1;

    do {
      const respuesta = await firstValueFrom(this.adminService.listarUsuarios({
        q: consulta.q,
        activo: consulta.activo,
        pagina,
        por_pagina: POR_PAGINA_EXPORTACION
      }));
      todos.push(...(respuesta.datos || []).filter(u => !u.es_admin));
      paginasTotales = respuesta.total_paginas;
      pagina++;
    } while (pagina <= paginasTotales);

    return todos;
  }

  obtenerColorPopularidad(popularidad: string): string {
    return this.estadisticasService.obtenerColorPopularidad(popularidad);
  }

  async exportarExcel(): Promise<void> {
    let usuarios: Usuario[];
    try {
      usuarios = await this.obtenerUsuariosParaExportar();
    } catch (error) {
      console.error('Error al obtener usuarios para exportar:', error);
      this.alertas.error('No se pudieron obtener los usuarios para exportar');
      return;
    }

    if (usuarios.length === 0) {
      this.alertas.advertencia('No hay usuarios para exportar');
      return;
    }

    try {
      const datosExportar = usuarios.map(usuario => ({
        'ID': usuario.id,
        'Nombre de Usuario': usuario.nombre_usuario || '',
        'Email': usuario.email,
        'Rol': usuario.rol?.nombre || 'Usuario',
        'Estado': usuario.activo ? 'Activo' : 'Inactivo',
        'Verificado': usuario.verificado ? 'Sí' : 'No',
        'Fecha Registro': this.formatearFecha(usuario.fecha_creacion)
      }));

      const ws: XLSX.WorkSheet = XLSX.utils.json_to_sheet(datosExportar);

      const columnWidths = [
        { wch: 8 },
        { wch: 30 },
        { wch: 35 },
        { wch: 15 },
        { wch: 12 },
        { wch: 12 },
        { wch: 15 }
      ];
      ws['!cols'] = columnWidths;

      const wb: XLSX.WorkBook = XLSX.utils.book_new();
      XLSX.utils.book_append_sheet(wb, ws, 'Usuarios');

      const fechaActual = this.obtenerFechaActual();
      const nombreArchivo = `usuarios_${fechaActual}.xlsx`;

      XLSX.writeFile(wb, nombreArchivo);

      this.alertas.exito('Archivo Excel generado exitosamente');
    } catch (error) {
      console.error('Error al exportar Excel:', error);
      this.alertas.error('Error al generar el archivo Excel');
    }
  }

  async exportarPDF(): Promise<void> {
    let usuarios: Usuario[];
    try {
      usuarios = await this.obtenerUsuariosParaExportar();
    } catch (error) {
      console.error('Error al obtener usuarios para exportar:', error);
      this.alertas.error('No se pudieron obtener los usuarios para exportar');
      return;
    }

    if (usuarios.length === 0) {
      this.alertas.advertencia('No hay usuarios para exportar');
      return;
    }

    try {
      const doc = new jsPDF('l', 'mm', 'a4');

      doc.setFontSize(18);
      doc.text('Reporte de Usuarios', 14, 15);

      doc.setFontSize(11);
      doc.text(`Fecha de generación: ${this.obtenerFechaHoraActual()}`, 14, 23);
      doc.text(`Total de usuarios: ${usuarios.length}`, 14, 29);

      const datosTabla = usuarios.map(usuario => [
        usuario.id.toString(),
        usuario.nombre_usuario || '',
        usuario.email,
        usuario.rol?.nombre || 'Usuario',
        usuario.activo ? 'Activo' : 'Inactivo',
        this.formatearFecha(usuario.fecha_creacion)
      ]);

      doc.autoTable({
        startY: 35,
        head: [['ID', 'Usuario', 'Email', 'Rol', 'Estado', 'Fecha Registro']],
        body: datosTabla,
        styles: {
          fontSize: 8,
          cellPadding: 2
        },
        headStyles: {
          fillColor: [41, 128, 185],
          textColor: 255,
          fontStyle: 'bold'
        },
        alternateRowStyles: {
          fillColor: [245, 245, 245]
        },
        columnStyles: {
          0: { cellWidth: 12 },
          1: { cellWidth: 50 },
          2: { cellWidth: 60 },
          3: { cellWidth: 30 },
          4: { cellWidth: 25 },
          5: { cellWidth: 32 }
        },
        margin: { left: 14, right: 14 }
      });

      const finalY = (doc as any).lastAutoTable.finalY || 35;
      doc.setFontSize(10);

      const activos = usuarios.filter(u => u.activo).length;
      const inactivos = usuarios.filter(u => !u.activo).length;

      doc.text(`Usuarios activos: ${activos}`, 14, finalY + 10);
      doc.text(`Usuarios inactivos: ${inactivos}`, 14, finalY + 16);

      const fechaActual = this.obtenerFechaActual();
      const nombreArchivo = `usuarios_${fechaActual}.pdf`;

      doc.save(nombreArchivo);

      this.alertas.exito('Archivo PDF generado exitosamente');
    } catch (error) {
      console.error('Error al exportar PDF:', error);
      this.alertas.error('Error al generar el archivo PDF');
    }
  }

  private formatearFecha(fecha: string | Date | null | undefined): string {
    if (!fecha) return '-';

    try {
      const fechaObj = new Date(fecha);
      const dia = String(fechaObj.getDate()).padStart(2, '0');
      const mes = String(fechaObj.getMonth() + 1).padStart(2, '0');
      const anio = fechaObj.getFullYear();
      return `${dia}/${mes}/${anio}`;
    } catch (error) {
      return '-';
    }
  }

  private obtenerFechaActual(): string {
    const fecha = new Date();
    const dia = String(fecha.getDate()).padStart(2, '0');
    const mes = String(fecha.getMonth() + 1).padStart(2, '0');
    const anio = fecha.getFullYear();
    return `${dia}-${mes}-${anio}`;
  }

  private obtenerFechaHoraActual(): string {
    const fecha = new Date();
    const dia = String(fecha.getDate()).padStart(2, '0');
    const mes = String(fecha.getMonth() + 1).padStart(2, '0');
    const anio = fecha.getFullYear();
    const horas = String(fecha.getHours()).padStart(2, '0');
    const minutos = String(fecha.getMinutes()).padStart(2, '0');
    return `${dia}/${mes}/${anio} ${horas}:${minutos}`;
  }

  formatearTiempo(segundos: number): string {
    return this.estadisticasService.formatearTiempo(segundos);
  }

  formatearTiempoMinutos(minutos: number): string {
    return this.estadisticasService.formatearTiempoDesdeMinutos(minutos);
  }

  private refrescarVista(): void {
    this.ngZone.run(() => this.cdr.markForCheck());
  }
}
