import { Injectable } from '@angular/core';
import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Observable, of } from 'rxjs';
import { catchError, map, timeout } from 'rxjs/operators';
import { environment } from '../../environments/environment';
import type { RespuestaPaginada } from '../modelos/paginacion.model';
import type { Usuario } from '../modelos/usuario.model';

export interface FiltrosUsuariosAdmin {
  q?: string;
  activo?: boolean;
  pagina?: number;
  por_pagina?: number;
}

export interface DashboardEstadisticas {
  usuarios: { total: number; activos: number; nuevos_mes: number; activos_7_dias: number };
  lecciones: { total: number; activas: number };
  examenes: {
    total: number;
    completados: number;
    aprobados: number;
    reprobados: number;
    intentos_30_dias: number;
  };
  practicas: { total: number; ultimos_7_dias: number; precision_promedio_30_dias: number };
  actividad_diaria: { fecha: string; cantidad: number }[];
  senas_dificiles: { sena: string; precision: number; intentos: number }[];
  rendimiento: { progreso_promedio: number };
}

export interface ModeloIA {
  id?: number;
  nombre: string;
  version?: string;
  accuracy?: number;
  loss?: number;
  accuracy_porcentaje?: string;
  num_clases?: number;
  total_imagenes?: number;
  epocas_entrenamiento?: number;
  activo: boolean;
  peso_ensemble?: number;
  fecha_creacion?: string;
  fecha_entrenamiento?: string;
  descripcion?: string;
  calidad?: string;
  estado_texto?: string;
  arquitectura?: string;
  tipo_modelo?: string;
  tamaño_mb?: number;
  parametros?: number;
  ruta_metadatos?: string;
  clases?: string[];
  origen?: string;
}

export interface RespuestaAPI<T = any> {
  exito: boolean;
  mensaje: string;
  datos?: T;
  errores?: string[];
}

/** Respuesta con `datos` obligatorio (usada por endpoints de inspección). */
export interface RespuestaConDatos<T = any> {
  exito: boolean;
  mensaje?: string;
  datos: T;
  errores?: string[];
}

export interface ModeloActivo {
  nombre: string;
  accuracy: number;
  num_clases: number;
  tipo: string;
  fecha_activacion: string;
  peso?: number;
}

export interface ConfiguracionEnsemble {
  total_modelos: number;
  modelos: ModeloActivo[];
}

export interface DatosActualizarUsuario {
  nombres?: string;
  apellido_paterno?: string;
  apellido_materno?: string;
  email?: string;
  telefono?: string;
  direccion?: string;
  fecha_nacimiento?: string;
}

type Metodo = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

interface OpcionesPeticion {
  body?: unknown;
  params?: HttpParams;
  ms?: number;
}

@Injectable({ providedIn: 'root' })
export class AdminService {
  private readonly apiUrl = `${environment.apiUrl}/admin`;
  private readonly TIMEOUT_MS = 15000;
  private readonly TIMEOUT_DELETE_MS = 30000;
  private readonly TIMEOUT_CORTO_MS = 10000;
  private readonly TIMEOUT_SUBIDA_MS = 60000;

  constructor(private http: HttpClient) { }

  private peticion<T>(metodo: Metodo, ruta: string, opciones: OpcionesPeticion = {}): Observable<T> {
    return this.http.request<T>(metodo, `${this.apiUrl}${ruta}`, {
      body: opciones.body,
      params: opciones.params
    }).pipe(timeout(opciones.ms ?? this.TIMEOUT_MS));
  }

  private peticionBlob(ruta: string, ms: number = this.TIMEOUT_SUBIDA_MS): Observable<Blob> {
    return this.http
      .get(`${this.apiUrl}${ruta}`, { responseType: 'blob' })
      .pipe(timeout(ms));
  }

  /**
   * Devuelve un fallback tipado como `T`. El `datos: undefined` permite que
   * encaje tanto en `RespuestaAPI` (datos opcional) como en
   * `RespuestaConDatos` (datos obligatorio, pero `any` acepta undefined).
   */
  private handleError<T = RespuestaAPI>(
    error: HttpErrorResponse,
    operacion: string = 'operación'
  ): Observable<T> {
    const detalle = error.error?.detail;
    const mensaje = error.error instanceof ErrorEvent
      ? `Error de conexión: ${error.error.message}`
      : (typeof detalle === 'string' ? detalle : null)
        || error.error?.mensaje
        || error.message
        || `Error en ${operacion}`;

    const fallback = { exito: false, mensaje, datos: undefined, errores: [mensaje] };
    return of(fallback as unknown as T);
  }

  obtenerDashboard(): Observable<DashboardEstadisticas> {
    return this.peticion('GET', '/dashboard');
  }

  listarUsuarios(filtros: FiltrosUsuariosAdmin = {}): Observable<RespuestaPaginada<Usuario>> {
    let params = new HttpParams()
      .set('pagina', (filtros.pagina ?? 1).toString())
      .set('por_pagina', (filtros.por_pagina ?? 10).toString());
    const q = filtros.q?.trim();
    if (q) params = params.set('q', q);
    if (filtros.activo !== undefined) params = params.set('activo', filtros.activo.toString());

    return this.peticion<RespuestaPaginada<Usuario>>('GET', '/usuarios', { params });
  }

  obtenerEstadisticasUsuario(usuarioId: number): Observable<any> {
    return this.peticion('GET', `/usuarios/${usuarioId}/estadisticas`);
  }

  obtenerProgresoDetalladoUsuario(usuarioId: number): Observable<RespuestaAPI> {
    return this.peticion('GET', `/usuarios/${usuarioId}/progreso-detallado`);
  }

  cambiarEstadoUsuario(usuarioId: number, activo: boolean): Observable<RespuestaAPI> {
    return this.peticion('PATCH', `/usuarios/${usuarioId}/estado`, {
      params: new HttpParams().set('activo', activo.toString())
    });
  }

  asignarRol(usuarioId: number, rolId: number): Observable<RespuestaAPI> {
    return this.peticion<RespuestaAPI>('PUT', `/usuarios/${usuarioId}/rol`, {
      params: new HttpParams().set('rol_id', rolId.toString())
    }).pipe(catchError(error => this.handleError(error, 'asignar rol')));
  }

  actualizarUsuario(usuarioId: number, datos: DatosActualizarUsuario): Observable<RespuestaAPI> {
    let params = new HttpParams();

    Object.entries(datos).forEach(([clave, valor]) => {
      if (valor !== undefined && valor !== null && valor !== '') {
        params = params.set(clave, valor);
      }
    });

    return this.peticion<RespuestaAPI>('PUT', `/usuarios/${usuarioId}`, { params }).pipe(
      catchError(error => this.handleError(error, 'actualizar usuario'))
    );
  }

  eliminarUsuario(usuarioId: number): Observable<RespuestaAPI> {
    return this.peticion<RespuestaAPI>('DELETE', `/usuarios/${usuarioId}`).pipe(
      catchError(error => this.handleError(error, 'eliminar usuario'))
    );
  }

  subirContenidoLeccion(leccionId: number, archivo: File): Observable<RespuestaAPI> {
    const formData = new FormData();
    formData.append('archivo', archivo);

    return this.peticion('POST', `/lecciones/${leccionId}/contenido`, {
      body: formData,
      ms: this.TIMEOUT_SUBIDA_MS
    });
  }

  iniciarEntrenamiento(): Observable<RespuestaAPI> {
    return this.peticion('POST', '/modelo/entrenar', { body: {} });
  }

  obtenerEstadoModelo(): Observable<RespuestaAPI> {
    return this.peticion('GET', '/modelo/estado');
  }

  toggleModelo(nombreModelo: string): Observable<RespuestaAPI> {
    return this.peticion('POST', '/modelo/toggle', { body: { nombre_modelo: nombreModelo } });
  }

  listarModelos(): Observable<RespuestaAPI<ModeloIA[]>> {
    return this.peticion<RespuestaAPI<ModeloIA[]>>('GET', '/modelos').pipe(
      catchError(error => this.handleError(error, 'listar modelos'))
    );
  }

  activarModelo(nombreModelo: string): Observable<RespuestaAPI> {
    return this.peticion<RespuestaAPI>('POST', '/modelo/activar', {
      body: { nombre_modelo: nombreModelo }
    }).pipe(catchError(error => this.handleError(error, 'activar modelo')));
  }

  activarModeloForzado(nombreModelo: string, razon: string): Observable<RespuestaAPI> {
    return this.peticion<RespuestaAPI>(
      'POST',
      `/modelos/${encodeURIComponent(nombreModelo)}/activar-forzado?razon=${encodeURIComponent(razon)}`,
      { body: {}, ms: this.TIMEOUT_CORTO_MS }
    ).pipe(catchError(error => this.handleError(error, 'activar forzado')));
  }

  activarMultiplesModelos(nombresModelos: string[], pesos: number[] = []): Observable<RespuestaAPI> {
    if (nombresModelos.length < 1) {
      return of({ exito: false, mensaje: 'Debes seleccionar al menos 1 modelo' });
    }

    return this.peticion<RespuestaAPI>('POST', '/modelos/activar-multiples', {
      body: { nombres_modelos: nombresModelos, pesos },
      ms: this.TIMEOUT_CORTO_MS
    }).pipe(catchError(error => this.handleError(error, 'activar modelos')));
  }

  desactivarTodosModelos(): Observable<RespuestaAPI> {
    return this.peticion<RespuestaAPI>('POST', '/modelos/desactivar-todos', {
      body: {},
      ms: this.TIMEOUT_CORTO_MS
    }).pipe(catchError(error => this.handleError(error, 'desactivar modelos')));
  }

  obtenerConfiguracionEnsemble(): Observable<RespuestaAPI<ConfiguracionEnsemble>> {
    return this.peticion<RespuestaAPI<ConfiguracionEnsemble>>('GET', '/modelos/activos', {
      ms: this.TIMEOUT_CORTO_MS
    }).pipe(
      catchError(() => of({
        exito: true,
        mensaje: 'Configuración cargada',
        datos: { total_modelos: 0, modelos: [] }
      }))
    );
  }

  verificarExistenciaModelo(nombreModelo: string): Observable<boolean> {
    return this.listarModelos().pipe(
      map(response => !!response.exito && !!response.datos?.some(m => m.nombre === nombreModelo)),
      catchError(() => of(false))
    );
  }

  eliminarModelo(nombreModelo: string, eliminarVideos: boolean = false): Observable<RespuestaAPI> {
    if (!nombreModelo?.trim()) {
      return of({
        exito: false,
        mensaje: 'Nombre de modelo no válido',
        errores: ['El nombre del modelo no puede estar vacío']
      });
    }

    return this.peticion<RespuestaAPI>('DELETE', `/modelos/${encodeURIComponent(nombreModelo)}`, {
      params: new HttpParams().set('eliminar_videos', eliminarVideos.toString()),
      ms: this.TIMEOUT_DELETE_MS
    }).pipe(catchError(error => this.handleError(error, `eliminar modelo '${nombreModelo}'`)));
  }


  descargarModelo(nombre: string): Observable<Blob> {
    return this.peticionBlob(
      `/modelos/${encodeURIComponent(nombre)}/descargar`,
      this.TIMEOUT_SUBIDA_MS
    );
  }


  descargarMetadatosModelo(nombre: string): Observable<Blob> {
    return this.peticionBlob(
      `/modelos/${encodeURIComponent(nombre)}/descargar-metadatos`,
      this.TIMEOUT_MS
    );
  }


  verMetadatosModelo(nombre: string): Observable<RespuestaConDatos> {
    return this.peticion<RespuestaConDatos>(
      'GET',
      `/modelos/${encodeURIComponent(nombre)}/metadatos-json`
    ).pipe(
      catchError(error => this.handleError<RespuestaConDatos>(error, 'ver metadatos'))
    );
  }



  listarCatalogosConfusiones(): Observable<RespuestaConDatos<{ catalogos: any[] }>> {
    return this.peticion<RespuestaConDatos<{ catalogos: any[] }>>(
      'GET',
      '/modelos/catalogos'
    ).pipe(
      catchError(error =>
        this.handleError<RespuestaConDatos<{ catalogos: any[] }>>(error, 'listar catálogos')
      )
    );
  }


  verCatalogoConfusiones(nombre: string): Observable<RespuestaConDatos> {
    return this.peticion<RespuestaConDatos>(
      'GET',
      `/modelos/catalogos/${encodeURIComponent(nombre)}`
    ).pipe(
      catchError(error => this.handleError<RespuestaConDatos>(error, 'ver catálogo'))
    );
  }
}