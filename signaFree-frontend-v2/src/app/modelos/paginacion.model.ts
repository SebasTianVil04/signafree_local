/** Sobre paginado que devuelven los endpoints de listas del backend (`RespuestaLista`). */
export interface RespuestaPaginada<T = unknown> {
  exito: boolean;
  mensaje: string;
  datos: T[];
  total: number;
  pagina: number;
  por_pagina: number;
  total_paginas: number;
}

/** Parámetros de paginación opcionales para las consultas de lista. */
export interface ParametrosPaginacion {
  pagina?: number;
  por_pagina?: number;
}
