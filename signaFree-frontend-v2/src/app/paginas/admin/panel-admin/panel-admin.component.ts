import { ChangeDetectorRef, Component, OnInit, effect } from '@angular/core';
import { Router } from '@angular/router';
import { injectQuery, injectQueryClient } from '@tanstack/angular-query-experimental';
import { firstValueFrom } from 'rxjs';
import { AdminService, DashboardEstadisticas } from '../../../servicios/admin.service';

const QK_DASHBOARD = ['dashboardAdmin'] as const;
const STALE_DASHBOARD = 60 * 1000;

@Component({
  selector: 'app-panel-admin',
  templateUrl: './panel-admin.component.html',
  styleUrls: ['./panel-admin.component.scss'],
  standalone: false
})
export class PanelAdminComponent implements OnInit {
  estadisticas: DashboardEstadisticas | null = null;
  error: string | null = null;

  datosUsuarios: number[] = [];
  etiquetasUsuarios: string[] = [];

  datosActividad: number[] = [];
  etiquetasActividad: string[] = [];

  datosResultados: number[] = [];
  etiquetasResultados: string[] = [];

  opcionesMenu = [
    {
      titulo: 'Gestión de Usuarios',
      descripcion: 'Administrar usuarios del sistema',
      icono: 'bi-people-fill',
      ruta: '/admin/usuarios',
      color: 'primary'
    },
    {
      titulo: 'Gestión de Lecciones',
      descripcion: 'Crear y editar lecciones',
      icono: 'bi-journal-text',
      ruta: '/admin/lecciones',
      color: 'success'
    },
    {
      titulo: 'Entrenamiento de Modelo',
      descripcion: 'Entrenar modelo de reconocimiento',
      icono: 'bi-cpu',
      ruta: '/admin/entrenamiento',
      color: 'danger'
    },
    {
      titulo: 'Estadísticas',
      descripcion: 'Ver reportes y análisis',
      icono: 'bi-bar-chart-fill',
      ruta: '/admin/estadisticas',
      color: 'info'
    }
  ];

  private queryClient = injectQueryClient();

  private dashboardQuery = injectQuery(() => ({
    queryKey: QK_DASHBOARD,
    queryFn: () => firstValueFrom(this.adminService.obtenerDashboard()),
    staleTime: STALE_DASHBOARD
  }));

  constructor(
    private adminService: AdminService,
    private router: Router,
    private cdr: ChangeDetectorRef
  ) {
    effect(() => {
      const data = this.dashboardQuery.data();
      if (data) {
        this.estadisticas = data;
        this.prepararDatosGraficos();
        // Los datos llegan por TanStack Query: se marca la vista para que se pinte sin esperar un evento.
        this.cdr.markForCheck();
      }
    });

    effect(() => {
      if (this.dashboardQuery.isError()) {
        this.error = 'No se pudieron cargar los indicadores del panel';
        console.error('Error:', this.dashboardQuery.error());
      } else {
        this.error = null;
      }
    });
  }

  get cargando(): boolean {
    return this.dashboardQuery.isPending();
  }

  ngOnInit(): void {
  }

  cargarDashboard(): void {
    this.queryClient.invalidateQueries({ queryKey: QK_DASHBOARD });
  }

  prepararDatosGraficos(): void {
    if (!this.estadisticas) return;
    const e = this.estadisticas;

    this.datosUsuarios = [e.usuarios.activos, Math.max(0, e.usuarios.total - e.usuarios.activos)];
    this.etiquetasUsuarios = ['Activos', 'Inactivos'];

    this.datosActividad = e.actividad_diaria.map(d => d.cantidad);
    this.etiquetasActividad = e.actividad_diaria.map(d => this.formatearDia(d.fecha));

    this.datosResultados = [e.examenes.aprobados, e.examenes.reprobados];
    this.etiquetasResultados = ['Aprobados', 'Reprobados'];
  }

  porcentajeResultados(parte: number): number {
    const total = this.datosResultados.reduce((a, b) => a + b, 0);
    return total > 0 ? Math.round(((parte || 0) / total) * 100) : 0;
  }

  formatearDia(iso: string): string {
    const [, mes, dia] = iso.split('-');
    return `${dia}/${mes}`;
  }

  navegarA(ruta: string): void {
    this.router.navigate([ruta]);
  }

  calcularPorcentajeUsuariosActivos(): number {
    if (!this.estadisticas) return 0;
    const { total, activos } = this.estadisticas.usuarios;
    return total > 0 ? Math.round((activos / total) * 100) : 0;
  }

  calcularPorcentajeLeccionesActivas(): number {
    if (!this.estadisticas) return 0;
    const { total, activas } = this.estadisticas.lecciones;
    return total > 0 ? Math.round((activas / total) * 100) : 0;
  }
}
