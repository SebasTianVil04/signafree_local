import { Component } from '@angular/core';

@Component({
  selector: 'app-pie-pagina',
  templateUrl: './pie-pagina.component.html',
  styleUrls: ['./pie-pagina.component.scss'],
  standalone: false
})
export class PiePaginaComponent {
  readonly anioActual: number = new Date().getFullYear();
}