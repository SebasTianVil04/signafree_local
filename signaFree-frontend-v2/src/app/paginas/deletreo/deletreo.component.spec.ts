import { Component, EventEmitter, Input, Output } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';

import { DeletreoComponent } from './deletreo.component';

@Component({
  selector: 'app-camara-reconocimiento',
  template: '',
  standalone: false,
})
class CamaraReconocimientoStubComponent {
  @Input() senaObjetivo = '';
  @Input() categoriaId = 0;
  @Input() umbralConfianza = 0;
  @Output() resultadoEmitido = new EventEmitter<any>();

  reanudar(): void {}
}

describe('DeletreoComponent', () => {
  let component: DeletreoComponent;
  let fixture: ComponentFixture<DeletreoComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      declarations: [DeletreoComponent, CamaraReconocimientoStubComponent],
      imports: [FormsModule],
    }).compileComponents();

    fixture = TestBed.createComponent(DeletreoComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('muestra error si el nombre no tiene letras válidas', () => {
    component.nombreObjetivo = '123';
    component.iniciarPractica();

    expect(component.error).toBeTruthy();
    expect(component.modoGuiado).toBeFalse();
  });

  it('separa el nombre en letras e inicia el modo guiado', () => {
    component.nombreObjetivo = 'Leo';
    component.iniciarPractica();

    expect(component.modoGuiado).toBeTrue();
    expect(component.letrasObjetivo).toEqual(['L', 'E', 'O']);
    expect(component.letraActual).toBe('L');
  });

  it('avanza a la siguiente letra cuando la seña es correcta y la precisión alcanza', () => {
    component.nombreObjetivo = 'Leo';
    component.iniciarPractica();

    component.procesarResultado({ sena_reconocida: 'L', precision: 0.95 });

    expect(component.respuestaCorrecta).toBeTrue();
    expect(component.letraActualIndex).toBe(1);
    expect(component.aciertos).toBe(1);
    expect(component.intentos).toBe(1);
  });

  it('no avanza cuando la seña detectada no coincide', () => {
    component.nombreObjetivo = 'Leo';
    component.iniciarPractica();

    component.procesarResultado({ sena_reconocida: 'A', precision: 0.95 });

    expect(component.respuestaCorrecta).toBeFalse();
    expect(component.mostrarRespuesta).toBeTrue();
    expect(component.letraActualIndex).toBe(0);
  });

  it('no avanza cuando la precisión es menor a la mínima', () => {
    component.nombreObjetivo = 'Leo';
    component.iniciarPractica();

    component.procesarResultado({ sena_reconocida: 'L', precision: 0.5 });

    expect(component.respuestaCorrecta).toBeFalse();
    expect(component.mostrarRespuesta).toBeTrue();
    expect(component.letraActualIndex).toBe(0);
  });

  it('marca la práctica como completada al acertar la última letra', () => {
    component.nombreObjetivo = 'A';
    component.iniciarPractica();

    component.procesarResultado({ sena_reconocida: 'A', precision: 0.9 });

    expect(component.completado).toBeTrue();
    expect(component.practicaEnCurso).toBeFalse();
  });
});