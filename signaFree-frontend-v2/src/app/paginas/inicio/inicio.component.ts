import { Component, OnInit, OnDestroy } from '@angular/core';
import { Router } from '@angular/router';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { AutenticacionService } from '../../servicios/autenticacion.service';
import { Usuario } from '../../modelos/usuario.model';

interface TarjetaAcceso {
  icono: string;
  titulo: string;
  descripcion: string;
  accion: string;
  ruta: string;
}

interface CifraImpacto {
  icono: string;
  valor: string;
  etiqueta: string;
  detalle?: string;
  fuente: string;
  url: string;
  local?: boolean;
}

@Component({
  selector: 'app-inicio',
  templateUrl: './inicio.component.html',
  styleUrls: ['./inicio.component.scss'],
  standalone: false
})
export class InicioComponent implements OnInit, OnDestroy {
  usuario: Usuario | null = null;

  readonly tarjetas: TarjetaAcceso[] = [
    {
      icono: '📚',
      titulo: 'Lecciones Interactivas',
      descripcion: 'Aprende paso a paso con nuestras lecciones estructuradas',
      accion: 'Ver lecciones',
      ruta: '/lecciones'
    },
    {
      icono: '📊',
      titulo: 'Seguimiento de Progreso',
      descripcion: 'Monitorea tu avance y obtén certificados',
      accion: 'Ver mi progreso',
      ruta: '/progreso'
    }
  ];

  readonly mensajeTitulo = 'Cada seña que aprendes es un puente';
  readonly mensajeTexto =
    'Miles de personas sordas en el Perú esperan ser escuchadas con las manos. ' +
    'Aprender Lengua de Señas Peruana te acerca a ellas, abre puertas y construye un país más inclusivo. ' +
    'Empieza hoy: una seña a la vez.';

  readonly cifras: CifraImpacto[] = [
    {
      icono: '👂',
      valor: '243,486',
      etiqueta: 'Personas con dificultad para oír',
      detalle: '7.6% de la población con discapacidad',
      fuente: 'INEI, Censos Nacionales 2017',
      url: 'https://www.inei.gob.pe/media/MenuRecursivo/publicaciones_digitales/Est/Lib1675/libro.pdf'
    },
    {
      icono: '🤟',
      valor: '8,790',
      etiqueta: 'Personas con LSP como lengua materna',
      fuente: 'INEI / Defensoría del Pueblo',
      url: 'https://www.defensoria.gob.pe/defensoria-del-pueblo-debe-facilitarse-el-aprendizaje-de-la-lengua-de-senas-peruana-y-promover-la-identidad-linguistica-y-cultural-de-las-personas-sordas/'
    },
    {
      icono: '📋',
      valor: '53,842',
      etiqueta: 'Personas sordas inscritas en el RNPCD',
      detalle: '29,923 hombres y 23,919 mujeres',
      fuente: 'MIMP / CONADIS',
      url: 'https://www.gob.pe/institucion/mimp/noticias/1251565-mimp-mas-de-53-mil-personas-con-discapacidad-auditiva-registradas-en-el-peru-demandan-politicas-publicas-inclusivas'
    },
    {
      icono: '🎓',
      valor: '+4,000',
      etiqueta: 'Estudiantes sordos atendidos en EBE',
      fuente: 'Ministerio de Educación',
      url: 'https://www.gob.pe/institucion/mimp/noticias/1251565-mimp-mas-de-53-mil-personas-con-discapacidad-auditiva-registradas-en-el-peru-demandan-politicas-publicas-inclusivas'
    },
    {
      icono: '📍',
      valor: '10,814',
      etiqueta: 'Personas con dificultad para oír en Piura',
      detalle: '6.4% de las 168,563 personas con discapacidad en Piura',
      fuente: 'INEI, Censo 2017, vía Defensoría del Pueblo (2020)',
      url: 'https://www.defensoria.gob.pe/defensoria-del-pueblo-urge-garantizar-educacion-inclusiva-para-personas-con-discapacidad-en-piura/',
      local: true
    },
    {
      icono: '🏫',
      valor: '20 de 65',
      etiqueta: 'Distritos de Piura con servicio de CEBE',
      detalle: 'Educación Básica Especial, 2023',
      fuente: 'DRE Piura, Plan de trabajo regional 2024',
      url: 'https://www.minedu.gob.pe/educacionbasicaespecial/pdf/plan-trabajo/01-dre-piura-plan-trabajo-regional-2024.pdf',
      local: true
    }
  ];

  private destroy$ = new Subject<void>();

  constructor(
    private autenticacionService: AutenticacionService,
    private router: Router
  ) {}

  ngOnInit(): void {
    this.autenticacionService.usuarioActual
      .pipe(takeUntil(this.destroy$))
      .subscribe(usuario => {
        this.usuario = usuario;
      });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  cerrarSesion(): void {
    this.autenticacionService.cerrarSesion().subscribe();
  }

  irA(ruta: string): void {
    if (!this.esRolUsuario) return;
    this.router.navigate([ruta]);
  }

  trackByRuta(_: number, tarjeta: TarjetaAcceso): string {
    return tarjeta.ruta;
  }

  trackByEtiqueta(_: number, cifra: CifraImpacto): string {
    return cifra.etiqueta;
  }

  get iniciales(): string {
    if (!this.usuario?.nombre_usuario) return '';
    return this.usuario.nombre_usuario.substring(0, 2).toUpperCase();
  }

  get nombreCompleto(): string {
    return this.usuario?.nombre_usuario || '';
  }

  get nombreRol(): string {
    if (!this.usuario) return '';
    if (this.usuario.es_admin) return 'Administrador';
    return this.usuario.rol?.nombre || 'Usuario';
  }

  get esAdmin(): boolean {
    return !!this.usuario?.es_admin;
  }

  get esRolUsuario(): boolean {
    if (!this.usuario || this.usuario.es_admin) return false;
    const rol = (this.usuario.rol?.nombre || '').trim().toLowerCase();
    return rol === 'usuario';
  }
}