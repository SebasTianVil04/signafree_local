import { Injectable } from '@angular/core';
import { CanActivate, ActivatedRouteSnapshot, RouterStateSnapshot, Router, UrlTree } from '@angular/router';
import { Observable, of } from 'rxjs';
import { catchError, map } from 'rxjs/operators';
import { AutenticacionService } from '../servicios/autenticacion.service';

@Injectable({
  providedIn: 'root'
})
export class PermisoGuard implements CanActivate {

  constructor(
    private authService: AutenticacionService,
    private router: Router
  ) {}

  canActivate(
    route: ActivatedRouteSnapshot,
    state: RouterStateSnapshot
  ): Observable<boolean | UrlTree> {
    return this.authService.cargarUsuarioSiEsNecesario().pipe(
      map(usuario => {
        if (!usuario) {
          return this.router.createUrlTree(['/login'], { queryParams: { returnUrl: state.url } });
        }

        const permisoRequerido = route.data['permiso'] as string | undefined;

        if (!permisoRequerido || !this.authService.tienePermiso(permisoRequerido)) {
          return this.router.createUrlTree(['/inicio']);
        }

        return true;
      }),
      catchError(() =>
        of(this.router.createUrlTree(['/login'], { queryParams: { returnUrl: state.url } }))
      )
    );
  }
}