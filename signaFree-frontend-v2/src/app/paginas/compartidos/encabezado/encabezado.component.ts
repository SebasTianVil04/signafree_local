import { ChangeDetectorRef, Component, DestroyRef, HostListener, NgZone, OnDestroy, OnInit } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router, NavigationEnd } from '@angular/router';
import { EMPTY } from 'rxjs';
import { catchError, distinctUntilChanged, filter, finalize, map, switchMap, tap } from 'rxjs/operators';
import { AutenticacionService } from '../../../servicios/autenticacion.service';
import { MenuService } from '../../../servicios/menu.service';
import { Usuario } from '../../../modelos/usuario.model';
import { MenuItemPublico } from '../../../modelos/menu.model';

const BREAKPOINT_MOVIL = 900;
const CLAVE_CACHE_MENU = 'sf_menu_cache';

@Component({
  selector: 'app-encabezado',
  templateUrl: './encabezado.component.html',
  styleUrls: ['./encabezado.component.scss'],
  standalone: false
})
export class EncabezadoComponent implements OnInit, OnDestroy {
  usuario: Usuario | null = null;
  menuItems: MenuItemPublico[] = [];
  menuAbierto = false;
  menuUsuarioAbierto = false;
  submenuAbierto: string | null = null;
  cargandoMenu = false;

  private claveUsuario: string | null = null;
  private tuvoUsuario = false;

  constructor(
    private autenticacionService: AutenticacionService,
    private menuService: MenuService,
    private router: Router,
    private destroyRef: DestroyRef,
    private cdr: ChangeDetectorRef,
    private ngZone: NgZone
  ) {}

  ngOnInit(): void {
    this.autenticacionService.usuarioActual
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(usuario => {
        this.usuario = usuario;
        if (usuario) {
          this.tuvoUsuario = true;
          this.claveUsuario = this.generarClave(usuario);
          if (this.menuItems.length === 0) {
            this.restaurarCache();
          }
        } else {
          this.claveUsuario = null;
          if (this.tuvoUsuario) {
            this.borrarCache();
            this.tuvoUsuario = false;
          }
        }
        this.refrescarVista();
      });

    this.autenticacionService.usuarioActual
      .pipe(
        map(usuario => (usuario ? this.generarClave(usuario) : null)),
        distinctUntilChanged(),
        tap(clave => {
          if (!clave) {
            this.menuItems = [];
            this.cargandoMenu = false;
            this.menuService.limpiar();
            this.cerrarMenus();
          } else {
            this.cargandoMenu = this.menuItems.length === 0;
          }
        }),
        switchMap(clave =>
          clave
            ? this.menuService.cargarMenu().pipe(
                catchError(err => {
                  console.error('Error cargando menú:', err);
                  return EMPTY;
                }),
                finalize(() => (this.cargandoMenu = false))
              )
            : EMPTY
        ),
        takeUntilDestroyed(this.destroyRef)
      )
      .subscribe();

    this.menuService.menu$
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(items => {
        if (items && items.length > 0) {
          this.menuItems = items;
          this.cargandoMenu = false;
          this.guardarCache();
        } else if (!this.usuario) {
          this.menuItems = [];
        }
        this.refrescarVista();
      });

    this.router.events
      .pipe(
        filter(event => event instanceof NavigationEnd),
        takeUntilDestroyed(this.destroyRef)
      )
      .subscribe(() => this.cerrarMenus());
  }

  ngOnDestroy(): void {
    document.body.style.overflow = '';
  }

  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent): void {
    const target = event.target as HTMLElement;
    const navbar = document.querySelector('.navbar');
    if (navbar && !navbar.contains(target)) {
      this.submenuAbierto = null;
      this.menuUsuarioAbierto = false;
    }
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.cerrarMenus();
  }

  @HostListener('window:resize')
  onResize(): void {
    if (window.innerWidth > BREAKPOINT_MOVIL && this.menuAbierto) {
      this.cerrarMenus();
    }
  }

  toggleMenu(): void {
    this.menuAbierto = !this.menuAbierto;
    if (this.menuAbierto) {
      this.menuUsuarioAbierto = false;
      this.submenuAbierto = null;
      document.body.style.overflow = 'hidden';
    } else {
      document.body.style.overflow = '';
    }
  }

  toggleMenuUsuario(event: Event): void {
    event.stopPropagation();
    this.menuUsuarioAbierto = !this.menuUsuarioAbierto;
    if (this.menuUsuarioAbierto) {
      this.menuAbierto = false;
      this.submenuAbierto = null;
      document.body.style.overflow = '';
    }
  }

  toggleSubmenu(event: Event, key: string): void {
    event.preventDefault();
    event.stopPropagation();
    this.submenuAbierto = this.submenuAbierto === key ? null : key;
    if (this.submenuAbierto) {
      this.menuUsuarioAbierto = false;
    }
  }

  cerrarMenus(): void {
    this.menuAbierto = false;
    this.menuUsuarioAbierto = false;
    this.submenuAbierto = null;
    document.body.style.overflow = '';
  }

  cerrarSesion(event: Event): void {
    event.stopPropagation();
    this.borrarCache();
    this.menuService.limpiar();
    this.cerrarMenus();

    this.autenticacionService.cerrarSesion().subscribe({
      next: () => {},
      error: () => {
        this.autenticacionService.logout();
      }
    });
  }

  navegarA(event: Event, ruta?: string): void {
    event.preventDefault();
    event.stopPropagation();
    this.cerrarMenus();
    if (!ruta) return;
    this.router.navigateByUrl(this.normalizarRuta(ruta)).then(
      ok => {
        if (!ok) {
          console.warn('Navegación cancelada o bloqueada hacia:', ruta);
        }
      },
      err => console.error('Error navegando a', ruta, err)
    );
  }

  get iniciales(): string {
    if (!this.usuario?.nombre_usuario) return '';
    return this.usuario.nombre_usuario.substring(0, 2).toUpperCase();
  }

  get esAdmin(): boolean {
    return !!this.usuario?.es_admin;
  }

  get enRutaAdmin(): boolean {
    return this.router.url.split('?')[0].startsWith('/admin');
  }

  // Los administradores navegan con la barra lateral (app-menu-admin) en todas las rutas.
  get ocultarNavegacionHorizontal(): boolean {
    return this.esAdmin || this.enRutaAdmin;
  }

  get esUser(): boolean {
    if (!this.usuario || this.usuario.es_admin) return false;
    return (this.usuario.permisos?.length || 0) === 0;
  }

  get nombreRol(): string {
    if (!this.usuario) return '';
    if (this.usuario.es_admin) return 'Administrador';
    return this.usuario.rol?.nombre || 'Usuario';
  }

  esRutaActiva(ruta?: string): boolean {
    if (!ruta) return false;
    const destino = this.normalizarRuta(ruta);
    const url = this.router.url.split('?')[0].split('#')[0];
    return url === destino || url.startsWith(destino + '/');
  }

  trackByLabel(index: number, item: MenuItemPublico): string {
    return `${index}-${item.label}`;
  }

  private normalizarRuta(ruta: string): string {
    return ruta.startsWith('/') ? ruta : '/' + ruta;
  }

  private generarClave(usuario: Usuario): string {
    return `${usuario.nombre_usuario}|${usuario.es_admin}|${usuario.permisos?.length || 0}`;
  }

  // Fuerza la revisión de la vista cuando el estado de sesión cambia fuera de un evento del DOM.
  private refrescarVista(): void {
    this.ngZone.run(() => this.cdr.markForCheck());
  }

  private restaurarCache(): void {
    try {
      const raw = sessionStorage.getItem(CLAVE_CACHE_MENU);
      if (!raw) return;
      const cache = JSON.parse(raw) as { clave: string; items: MenuItemPublico[] };
      if (cache.clave === this.claveUsuario && Array.isArray(cache.items) && cache.items.length > 0) {
        this.menuItems = cache.items;
        this.cargandoMenu = false;
      }
    } catch {
      this.borrarCache();
    }
  }

  private guardarCache(): void {
    if (!this.claveUsuario || this.menuItems.length === 0) return;
    try {
      sessionStorage.setItem(
        CLAVE_CACHE_MENU,
        JSON.stringify({ clave: this.claveUsuario, items: this.menuItems })
      );
    } catch {}
  }

  private borrarCache(): void {
    try {
      sessionStorage.removeItem(CLAVE_CACHE_MENU);
    } catch {}
  }
}