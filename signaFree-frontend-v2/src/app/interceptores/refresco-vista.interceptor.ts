import { ApplicationRef, Injectable, NgZone } from '@angular/core';
import { HttpEvent, HttpHandler, HttpInterceptor, HttpRequest } from '@angular/common/http';
import { Observable } from 'rxjs';

/**
 * Las respuestas HTTP llegan a los componentes y actualizan campos planos, pero en este
 * proyecto eso no siempre redibuja la vista: los spinners quedan activos hasta el siguiente
 * clic. Este interceptor suscribe cada petición dentro de la zona de Angular y, después de
 * entregar cada evento al componente, fuerza una revisión de la vista.
 */
@Injectable()
export class RefrescoVistaInterceptor implements HttpInterceptor {
  constructor(private appRef: ApplicationRef, private ngZone: NgZone) {}

  intercept(request: HttpRequest<unknown>, next: HttpHandler): Observable<HttpEvent<unknown>> {
    return new Observable<HttpEvent<unknown>>(observador => {
      const suscripcion = this.ngZone.run(() => next.handle(request).subscribe({
        next: evento => {
          observador.next(evento);
          this.refrescar();
        },
        error: error => {
          observador.error(error);
          this.refrescar();
        },
        complete: () => observador.complete()
      }));

      return () => suscripcion.unsubscribe();
    });
  }

  // Se programa fuera de la revisión actual: llamar a tick() de forma síncrona dentro de
  // otra revisión lanza NG0101 y corta la entrega de la respuesta al componente.
  private refrescar(): void {
    setTimeout(() => {
      try {
        this.appRef.tick();
      } catch {
        // Si la revisión ya está en curso, Angular actualizará la vista en el siguiente ciclo.
      }
    });
  }
}
