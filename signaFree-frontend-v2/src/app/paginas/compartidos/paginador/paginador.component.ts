import { Component, EventEmitter, Input, Output } from '@angular/core';

export type ElementoPaginador = number | 'puntos';

let contadorPaginador = 0;

@Component({
  selector: 'app-paginador',
  templateUrl: './paginador.component.html',
  styleUrls: ['./paginador.component.scss'],
  standalone: false
})
export class PaginadorComponent {
  @Input() pagina = 1;
  @Input() porPagina = 10;
  @Input() total = 0;
  @Input() totalPaginas = 1;
  @Input() opciones: number[] = [5, 10, 20, 50, 100];
  @Input() deshabilitado = false;

  @Output() paginaCambiada = new EventEmitter<number>();
  @Output() porPaginaCambiado = new EventEmitter<number>();

  readonly idSelect = `paginador-por-pagina-${++contadorPaginador}`;

  private readonly ancho = 1;

  get ultimaPagina(): number {
    return Math.max(1, this.totalPaginas);
  }

  get desde(): number {
    return this.total === 0 ? 0 : (this.pagina - 1) * this.porPagina + 1;
  }

  get hasta(): number {
    return Math.min(this.pagina * this.porPagina, this.total);
  }

  /**
   * Opciones del selector de tamaño. Incluye siempre el `porPagina` actual para que el
   * select nunca muestre otro valor distinto al del componente (un select sin la opción
   * correspondiente muestra la primera, p. ej. 5, aunque `porPagina` sea otro).
   */
  get opcionesSelect(): number[] {
    return [...new Set([...this.opciones, this.porPagina])].sort((a, b) => a - b);
  }

  get puedeAnterior(): boolean {
    return !this.deshabilitado && this.pagina > 1;
  }

  get puedeSiguiente(): boolean {
    return !this.deshabilitado && this.pagina < this.ultimaPagina;
  }

  /** Números de página con elipsis (`'puntos'`) cuando hay muchas páginas. */
  get elementos(): ElementoPaginador[] {
    const ultima = this.ultimaPagina;
    if (ultima <= 7) {
      return Array.from({ length: ultima }, (_, i) => i + 1);
    }

    const actual = Math.min(Math.max(this.pagina, 1), ultima);
    const inicio = Math.max(2, actual - this.ancho);
    const fin = Math.min(ultima - 1, actual + this.ancho);
    const resultado: ElementoPaginador[] = [1];

    if (inicio > 2) {
      resultado.push('puntos');
    }
    for (let p = inicio; p <= fin; p++) {
      resultado.push(p);
    }
    if (fin < ultima - 1) {
      resultado.push('puntos');
    }
    resultado.push(ultima);

    return resultado;
  }

  irA(pagina: number): void {
    if (this.deshabilitado || pagina === this.pagina || pagina < 1 || pagina > this.ultimaPagina) {
      return;
    }
    this.paginaCambiada.emit(pagina);
  }

  cambiarPorPagina(evento: Event): void {
    const valor = Number((evento.target as HTMLSelectElement).value);
    if (!Number.isFinite(valor) || valor < 1 || valor === this.porPagina) {
      return;
    }
    this.porPaginaCambiado.emit(valor);
  }
}
