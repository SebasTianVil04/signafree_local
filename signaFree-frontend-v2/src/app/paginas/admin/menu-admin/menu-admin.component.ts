import { Component } from '@angular/core';
import { Router } from '@angular/router';

@Component({
  selector: 'app-menu-admin',
  templateUrl: './menu-admin.component.html',
  styleUrl: './menu-admin.component.scss',
  standalone: false
})
export class MenuAdminComponent {
  menuAbierto = false;

  constructor(private router: Router) {}

  enSeccion(rutas: string[]): boolean {
    const url = this.router.url.split('?')[0].split('#')[0];
    return rutas.some(ruta => url === ruta || url.startsWith(ruta + '/'));
  }

  alternarMenu(): void {
    this.menuAbierto = !this.menuAbierto;
  }

  cerrarMenu(): void {
    this.menuAbierto = false;
  }
}
